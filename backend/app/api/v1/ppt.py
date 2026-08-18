"""PPT功能API接口（13 端点，契约见 03_API接口文档.md 第 5 章）

状态机：outlining → outline_confirmed → generating → completed/failed
- POST /outline 创建项目（status=outlining）
- PUT  /outline/{id} 编辑大纲 → outline_confirmed
- POST /generate/{id} 生成（仅 outline_confirmed / failed 可重试）
- 任一步失败置 failed，failed 允许重新生成

E5 模板管理（admin）：/admin/templates 列表/上传/设默认/删除
G7 文件清理：DELETE /projects/{id} 删除项目并联动删除生成的 .pptx 文件
"""

import asyncio
import os
import re
import uuid
from pathlib import Path
from typing import Optional, Set

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse
from loguru import logger
from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_session, get_db
from app.core.deps import get_current_user, require_role
from app.core.rate_limit import rate_limiter
from app.core.response import BizException, success_response
from app.models.ppt import PptProject
from app.models.ppt_template import PptTemplate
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
from app.services.qianfan_ppt_service import qianfan_ppt_service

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

# E5：上传模板大小上限（.pptx ≤ 20MB）
_TEMPLATE_MAX_SIZE = 20 * 1024 * 1024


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
@router.post("/outline", summary="生成PPT大纲并创建项目（D6 限流）")
async def generate_outline(
    request: GenerateOutlineIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _: None = Depends(rate_limiter("ppt_outline", settings.RATE_LIMIT_PPT_MAX)),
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
        engine=request.engine,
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
            engine=project.engine or "auto",
        )
    )

    return success_response(data={"project_id": project_id, "status": "generating"})


async def _mark_completed(project_id: int, file_path: str, outline: dict):
    """独立 session 更新项目为完成态（百度/本地两引擎共用）。"""
    async with async_session() as db:
        project = await db.get(PptProject, project_id)
        if project is not None:
            project.status = "completed"
            project.file_path = file_path
            project.outline = outline  # 回写增强后的逐页内容
            await db.commit()


async def _generate_ppt_async(
    project_id: int, user_id: int, outline: dict, template: str, engine: str = "auto"
):
    """后台生成：按用户选择的引擎执行。

    engine:
      - auto:    百度千帆 AI PPT 主引擎 → 失败自动回退本地渲染（兜底）
      - qianfan: 强制百度千帆，失败置 failed（不自动回退）
      - local:   强制本地渲染（python-pptx）

    重要：使用独立 Session（async_session 新建），不可复用请求级 session
    （契约注意事项 3）；进度按阶段写入内存缓存。
    异常处理：两引擎均失败时置 failed，failed 允许重新生成。
    """
    try:
        # ---- 百度千帆 AI PPT 引擎（auto 优先 / qianfan 强制） ----
        if engine in ("auto", "qianfan"):
            # 整个百度分支（含 Redis 额度查询）都作为「可回退」逻辑包在内层 try：
            # auto 模式下未配置 Key / 额度耗尽 / Redis 不可用 / 网络异常，一律落到本地引擎，不置 failed。
            try:
                if qianfan_ppt_service.is_configured():
                    # 原子占额：consume_quota 内部 INCR 后返回是否仍未超限，
                    # 避免「先查后消费」在并发下双双通过检查、突破每日上限。
                    if await qianfan_ppt_service.consume_quota():
                        outline_md = qianfan_ppt_service.outline_to_markdown(outline)
                        _progress_cache[project_id] = {"progress": 5, "detail": "正在提交百度 AI 生成"}
                        ppt_url = await qianfan_ppt_service.generate(
                            outline_md,
                            query=outline.get("title", ""),
                            title=outline.get("title", ""),
                            progress_cb=lambda p, d: _progress_cache.update(
                                {project_id: {"progress": p, "detail": d}}
                            ),
                        )
                        _progress_cache[project_id] = {"progress": 90, "detail": "正在下载 PPT 文件"}
                        file_path = await qianfan_ppt_service.download_ppt(ppt_url, project_id, user_id)
                        await _mark_completed(project_id, file_path, outline)
                        logger.info(f"PPT 生成完成（百度引擎） project_id={project_id}")
                        return
                    logger.info("百度 AI PPT 当日额度已用完 project_id={}", project_id)
                    if engine == "qianfan":
                        raise BizException(3001, "百度 AI PPT 当日免费额度已用完")
                elif engine == "qianfan":
                    raise BizException(3001, "百度 AI PPT 未配置 API Key")
            except Exception as e:
                if engine == "qianfan":
                    # 强制百度引擎：失败直接置 failed，不自动回退本地
                    raise
                logger.warning("百度 AI PPT 生成失败，回退本地渲染 project_id={}: {}", project_id, e)
                _progress_cache[project_id] = {"progress": 0, "detail": "百度引擎不可用，切换本地渲染"}

        # ---- 本地渲染引擎（auto 兜底 / local 强制） ----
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
        await _mark_completed(project_id, file_path, outline)
        logger.info(f"PPT 生成完成（本地引擎） project_id={project_id}")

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
            "engine": project.engine or "auto",
            "created_at": project.created_at,
        }
    )


# ========== 4.5 百度 AI PPT 引擎额度查询 ==========
@router.get("/quota", summary="查询百度 AI PPT 引擎当日免费额度")
async def get_ppt_quota(
    current_user: User = Depends(get_current_user),
):
    """返回 {engine, configured, used, limit, remaining}，供前端引擎/额度提示。

    仅读 Redis 计数，不涉及任何密钥；engine=qianfan 表示下一单将走百度引擎。
    """
    configured = qianfan_ppt_service.is_configured()
    used, limit = await qianfan_ppt_service.get_daily_quota()
    remaining = max(limit - used, 0)
    return success_response(data={
        "engine": "qianfan" if configured and remaining > 0 else "local",
        "configured": configured,
        "used": used,
        "limit": limit,
        "remaining": remaining,
    })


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


# ========== 8. 模板列表（E5：内置映射 + 数据库上传模板合并） ==========
@router.get("/templates", summary="获取模板列表")
async def list_templates(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """合并返回内置模板（template_mapping.json）与管理员上传模板（ppt_templates 表）。"""
    builtin = template_service.list_templates()

    # 上传模板（is_builtin=False）从 DB 读取
    result = await db.execute(
        select(PptTemplate).where(PptTemplate.is_builtin.is_(False))
    )
    uploaded = result.scalars().all()

    merged = [
        TemplateOut(**t).model_dump() for t in builtin
    ] + [
        TemplateOut(
            id=t.template_id,
            name=t.name,
            description=t.description or "",
            preview=Path(t.file_path).exists(),
        ).model_dump()
        for t in uploaded
    ]
    return success_response(data=merged)


# ========== 9. 删除项目（G7：联动清理生成的 .pptx 文件） ==========
@router.delete("/projects/{project_id}", summary="删除PPT项目（联动删除文件）")
async def delete_project(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """删除项目；生成中（generating）禁止删除，避免后台任务写入已删记录。"""
    project = await _get_owned_project(project_id, current_user.id, db)

    if project.status == "generating":
        raise BizException(4008, "生成中不可删除，请等待生成完成")

    # 联动删除生成的 .pptx 文件（G7 文件清理）
    if project.file_path:
        try:
            if os.path.exists(project.file_path):
                os.remove(project.file_path)
        except OSError as e:
            logger.warning("删除 PPT 文件失败 project_id={} : {}", project_id, e)

    await db.delete(project)
    await db.commit()
    return success_response(message="项目已删除")


# ========== 10-13. 模板管理（E5，admin 专属） ==========
def _slugify(name: str) -> str:
    """将上传文件名转为安全的模板标识（字母数字下划线，其余转 _）。"""
    stem = Path(name).stem.lower()
    stem = re.sub(r"[^a-z0-9_]", "_", stem).strip("_")
    return stem or "template"


@router.get("/admin/templates", summary="管理员：模板列表（含内置）")
async def admin_list_templates(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """管理员查看全部模板（内置 + 上传），含 is_default/is_builtin 标记。"""
    result = await db.execute(select(PptTemplate).order_by(PptTemplate.id))
    templates = result.scalars().all()
    return success_response(data=[
        {
            "id": t.id,
            "template_id": t.template_id,
            "name": t.name,
            "description": t.description,
            "is_default": t.is_default,
            "is_builtin": t.is_builtin,
            "file_exists": Path(t.file_path).exists(),
            "created_at": t.created_at.isoformat() if t.created_at else None,
        }
        for t in templates
    ])


@router.post("/admin/templates", summary="管理员：上传PPT模板（.pptx）")
async def admin_upload_template(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role("admin")),
):
    """上传 .pptx 模板：文件存 PPT_TEMPLATE_DIR/{template_id}.pptx，登记到 ppt_templates 表。"""
    filename = file.filename or "template.pptx"
    if not filename.lower().endswith(".pptx"):
        raise BizException(code=2003, message="仅支持 .pptx 模板文件")

    content = await file.read()
    if not content:
        raise BizException(code=2002, message="上传文件为空")
    if len(content) > _TEMPLATE_MAX_SIZE:
        raise BizException(code=2002, message="模板文件超过大小限制（最大 20MB）")

    # 模板标识：文件名 slug 化；冲突时追加随机后缀，循环确保唯一
    # （避免同名多次上传时用确定性后缀仍可能与既有记录冲突，触发唯一约束异常）
    template_id = _slugify(Path(filename).stem)
    while (await db.execute(
        select(PptTemplate).where(PptTemplate.template_id == template_id)
    )).scalar_one_or_none() is not None:
        template_id = f"{template_id}_{uuid.uuid4().hex[:6]}"

    os.makedirs(settings.PPT_TEMPLATE_DIR, exist_ok=True)
    file_path = os.path.join(settings.PPT_TEMPLATE_DIR, f"{template_id}.pptx")
    with open(file_path, "wb") as f:
        f.write(content)

    template = PptTemplate(
        template_id=template_id,
        name=Path(filename).stem,
        description="管理员上传模板",
        file_path=file_path,
        is_default=False,
        is_builtin=False,
        created_by=admin.id,
    )
    db.add(template)
    await db.commit()
    await db.refresh(template)
    return success_response(
        data={"id": template.id, "template_id": template.template_id},
        message="模板上传成功",
    )


@router.put("/admin/templates/{template_id}/default", summary="管理员：设为默认模板")
async def admin_set_default_template(
    template_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """将指定上传模板设为默认；同一时间仅一个默认（其余清零）。"""
    template = (await db.execute(
        select(PptTemplate).where(PptTemplate.template_id == template_id)
    )).scalar_one_or_none()
    if template is None:
        raise BizException(code=2001, message="模板不存在", http_status=404)

    await db.execute(update(PptTemplate).values(is_default=False))
    template.is_default = True
    await db.commit()
    return success_response(message="已设为默认模板")


@router.delete("/admin/templates/{template_id}", summary="管理员：删除上传模板")
async def admin_delete_template(
    template_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """删除上传模板（内置模板受保护不可删）；联动删除文件与登记记录。"""
    template = (await db.execute(
        select(PptTemplate).where(PptTemplate.template_id == template_id)
    )).scalar_one_or_none()
    if template is None:
        raise BizException(code=2001, message="模板不存在", http_status=404)
    if template.is_builtin:
        raise BizException(code=1001, message="内置模板不可删除")

    try:
        if os.path.exists(template.file_path):
            os.remove(template.file_path)
    except OSError as e:
        logger.warning("删除模板文件失败: {}", e)

    await db.delete(template)
    await db.commit()
    return success_response(message="模板已删除")
