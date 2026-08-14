// api/recognition.ts — 隐患识别模块 API 封装
// 职责：封装隐患智能识别接口（YOLOv8 定位 + VLM 语义判定），返回已解包统一响应体 {code, message, data}
import { post, type ApiResponse } from './request'

// ---- 类型定义 ----

// 单个检测目标：YOLO 定位 + VLM 语义判定
export interface DetectionItem {
  bbox: [number, number, number, number] // 边界框像素坐标 [x1, y1, x2, y2]
  label: string // YOLO 类别标签
  confidence: number // YOLO 置信度
  is_violation: boolean // 是否判定为违规/隐患
  reason: string // 违规原因说明
  regulation: string // 违反的规范/条文
  suggestion: string // 整改建议
}

// 表单自动填充建议（空串表示不填充）
export interface FormSuggestion {
  title: string
  description: string
  level: string
  category: string
}

// 识别接口完整响应
export interface RecognitionResponse {
  original_image_url: string // 原图访问 URL
  annotated_image_url: string // 标注图访问 URL（带框 + 中文原因）
  detections: DetectionItem[]
  form_suggestion: FormSuggestion | null
}

// ---- API 函数 ----

// 隐患识别：上传图片 → 标注图 + 识别结果 + 表单建议
export function detectHazard(file: File): Promise<ApiResponse<RecognitionResponse>> {
  const formData = new FormData()
  formData.append('file', file)
  return post<RecognitionResponse>('/recognition/detect', formData)
}
