"""PPT功能API接口（8 端点，契约见 03_API接口文档.md 第 5 章）

状态机：outlining → outline_confirmed → generating → completed/failed
- POST /outline 创建项目（status=outlining）
- PUT  /outline/{id} 编辑大纲 → outline_confirmed
- POST /generate/{id} 生成（仅 outline_confirmed / failed 可重试）
- 任一步失败置 failed，failed 允许重新生成
"""

import asyncio
from pathlib import Path
from typing import Optional, Set

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from loguru import logger
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_session, get_db
from app.core.deps import get_current_user
from app.core.response import BizException, success_response
from app.models.ppt import PptProject
from app.models.user import User
from app.schemas.ppt import (
    GenerateOutlineIn,
    GenerateSlideIn,
    PptProjectListItem,
    TemplateOut,
    UpdateOutlineIn,
)
from app.services.ppt_generator import PPTGenerator
from app.services.ppt_service import PPTService
from app.services.ppt_template_service import PPTTemplateService

router = APIRouter()

# ---------- 服务实例 ----------
template_service = PPTTemplateService()
ppt_service = PPTService()
ppt_generator = PPTGenerator()

# ---------- 后台生成进度缓存（进程内有效） ----------
# E6：结构升级为 {progress: 0-100, detail: 阶段描述}，供前端轮询展示明细
_progress_cache: dict[int, dict] = {}
# 持有后台任务引用，防止被 GC 回收导致任务中断
_bg_tasks: Set[asyncio.Task] = set()


# ========== 辅助函数 ==========
async def _get_owned_project(project_id: int, user_id: int, db: AsyncSession) -> PptProject:
    """获取当前用户拥有的项目；不存在或越权统一返回 404 / code=2001（契约）"""
    query = select(PptProject).where(
        and_(PptProject.id == project_id, PptProject.user_id == user_id)
    )
    result = await db.execute(query)
    project = result.scalar_one_or_none()

    if not project:
        raise BizException(2001, "PPT项目不存在", http_status=404)

    return project


def _spawn_bg_task(coro):
    """启动后台任务并持有引用，防止被垃圾回收"""
    task = asyncio.create_task(coro)
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


# ========== 1. 生成大纲（创建项目） ==========
@router.post("/outline", summary="生成PPT大纲并创建项目")
async def generate_outline(
    request: GenerateOutlineIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """生成大纲，创建项目（status=outlining），返回 {project_id, title, outline}"""
    outline_data = await ppt_service.generate_outline(
        theme=request.theme,
        keywords=request.keywords,
        template=request.template,
        slide_count=request.slide_count,
        extra_requirements=request.extra_requirements,
    )

    project = PptProject(
        user_id=current_user.id,
        theme=request.theme,
        keywords=request.keywords,
        slide_count=request.slide_count,
        template=request.template,
        outline=outline_data,
        status="outlining",
    )

    db.add(project)
    await db.commit()
    await db.refresh(project)

    return success_response(
        data={"project_id": project.id, "title": outline_data["title"], "outline": outline_data}
    )


# ========== 2. 编辑大纲并确认 ==========
@router.put("/outline/{project_id}", summary="编辑大纲并确认")
async def update_outline(
    project_id: int,
    request: UpdateOutlineIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """编辑大纲，status → outline_confirmed"""
    project = await _get_owned_project(project_id, current_user.id, db)

    # 生成中/已完成不可再编辑大纲
    if project.status in ("generating", "completed"):
        raise BizException(4004, "生成中或已完成的项目不可再编辑大纲")

    project.outline = request.outline
    project.status = "outline_confirmed"

    await db.commit()

    return success_response(data={"project_id": project_id, "status": "outline_confirmed"})


# ========== 3. 开始生成（异步后台任务） ==========
@router.post("/generate/{project_id}", summary="开始生成PPT")
async def start_generation(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """开始逐页生成，立即返回 {project_id, status: "generating"}（202 语义）"""
    project = await _get_owned_project(project_id, current_user.id, db)

    # 仅大纲已确认或失败后允许（契约：failed 可重试 generate）
    if project.status not in ("outline_confirmed", "failed"):
        raise BizException(4005, "当前状态不允许生成，需先确认大纲")

    # 先标记为生成中再提交，避免并发重复触发
    project.status = "generating"
    await db.commit()

    _spawn_bg_task(
        _generate_ppt_async(
            project_id=project.id,
            user_id=project.user_id,
            outline=project.outline,
            template=project.template,
        )
    )

    return success_response(data={"project_id": project_id, "status": "generating"})


async def _generate_ppt_async(project_id: int, user_id: int, outline: dict, template: str):
    """后台生成：逐页 LLM 内容 → python-pptx 渲染 → 更新状态。

    重要：使用独立 Session（async_session 新建），不可复用请求级 session
    （契约注意事项 3）；进度按已生成页数/总页数写入内存缓存。
    异常处理：任一步失败置 failed，failed 允许重新生成。
    """
    try:
        slides = outline.get("slides", [])
        total = max(len(slides), 1)
        _progress_cache[project_id] = {"progress": 0, "detail": "正在生成幻灯片内容"}

        # 1. 逐页生成详细内容（PPT_BATCH_SIZE 页一组并发，gather 保持返回顺序与 slides 一致）
        generated = await ppt_service.generate_all_slide_contents(
            outline, batch_size=settings.PPT_BATCH_SIZE
        )
        for idx, content in enumerate(generated):
            slides[idx]["content"] = content
            _progress_cache[project_id] = {
                "progress": int((idx + 1) / total * 85),
                "detail": f"正在生成第 {idx + 1}/{total} 页内容",
            }

        # 2. python-pptx 渲染（同步且耗时短，直接调用可接受）
        _progress_cache[project_id] = {"progress": 90, "detail": "正在渲染幻灯片样式"}
        file_path = ppt_generator.generate_ppt(
            project_id=project_id, user_id=user_id, outline=outline, template_id=template
        )

        # 3. 独立 session 更新状态与文件路径
        async with async_session() as db:
            project = await db.get(PptProject, project_id)
            if project is not None:
                project.status = "completed"
                project.file_path = file_path
                project.outline = outline  # 回写增强后的逐页内容
                await db.commit()

        logger.info(f"PPT 生成完成 project_id={project_id}")

    except Exception as e:
        logger.exception(f"PPT 生成失败 project_id={project_id}: {e}")
        async with async_session() as db:
            project = await db.get(PptProject, project_id)
            if project is not None:
                project.status = "failed"
                await db.commit()
    finally:
        # 进度缓存仅服务于生成中（generating）的轮询；终态 completed/failed
        # 由 status 端点直接读 DB 返回，故此处清理缓存，避免进程内 dict 无限增长。
        _progress_cache.pop(project_id, None)


# ========== 4. 查询生成状态 ==========
@router.get("/status/{project_id}", summary="查询生成状态")
async def get_generation_status(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """返回 {project_id, status, progress, detail, file_path, created_at}"""
    project = await _get_owned_project(project_id, current_user.id, db)

    # E6：进度明细——completed/failed 为终态，返回固定可行动文案；
    # 生成中（generating）从内存缓存读取后台任务写入的 {progress, detail}。
    # 失败详情已在后台任务 finally 中清理，此处不暴露内部错误细节（D8）。
    if project.status == "completed":
        progress, detail = 100, "生成完成"
    elif project.status == "failed":
        progress, detail = 100, "生成失败，请点击重试"
    else:
        cached = _progress_cache.get(project_id, {})
        progress = cached.get("progress", 0)
        detail = cached.get("detail", "正在准备生成")

    return success_response(
        data={
            "project_id": project.id,
            "status": project.status,
            "progress": progress,
            "detail": detail,
            "file_path": project.file_path,
            "created_at": project.created_at,
        }
    )


# ========== 5. 下载 PPT ==========
@router.get("/download/{project_id}", summary="下载PPT文件")
async def download_ppt(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """FileResponse + Content-Disposition（中文文件名自动 URL 编码）"""
    project = await _get_owned_project(project_id, current_user.id, db)

    if not project.file_path or not Path(project.file_path).exists():
        raise BizException(3007, "PPT文件不存在或已损坏", http_status=404)

    return FileResponse(
        path=project.file_path,
        filename=f"{project.theme}.pptx",
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )


# ========== 6. 项目分页列表 ==========
@router.get("/projects", summary="当前用户项目分页列表")
async def list_projects(
    page: int = 1,
    page_size: int = 10,
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """分页列表：{items, total, page, page_size}，items 为精简字段"""
    base_filter = [PptProject.user_id == current_user.id]
    if status:
        base_filter.append(PptProject.status == status)

    # 总条数
    count_q = select(func.count()).select_from(PptProject).where(*base_filter)
    total = (await db.execute(count_q)).scalar() or 0

    # 分页查询（按创建时间倒序）
    query = (
        select(PptProject)
        .where(*base_filter)
        .order_by(PptProject.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    projects = (await db.execute(query)).scalars().all()

    items = [PptProjectListItem.model_validate(p).model_dump() for p in projects]

    return success_response(data={"items": items, "total": total, "page": page, "page_size": page_size})


# ========== 7. 编辑单页 ==========
@router.put("/slides/{project_id}/{slide_index}", summary="编辑单页内容")
async def update_slide(
    project_id: int,
    slide_index: int,
    request: GenerateSlideIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """单页手动编辑（title / bullets 任选其一或都传）"""
    project = await _get_owned_project(project_id, current_user.id, db)

    outline = project.outline
    if not outline or "slides" not in outline:
        raise BizException(4006, "项目大纲不存在")

    slides = outline["slides"]
    if slide_index < 0 or slide_index >= len(slides):
        raise BizException(4007, "页面索引无效")

    slide = slides[slide_index]
    if request.title:
        slide["title"] = request.title
    if request.bullets:
        slide["content"] = "\n".join(request.bullets)

    await db.commit()

    return success_response(data={"project_id": project_id, "slide_index": slide_index, "updated": True})


# ========== 8. 模板列表 ==========
@router.get("/templates", summary="获取模板列表")
async def list_templates():
    """读 template_mapping.json，返回 [{id, name, description, preview}]"""
    templates = template_service.list_templates()
    return success_response(data=[TemplateOut(**t).model_dump() for t in templates])
