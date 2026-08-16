<!--
  PptTemplates.vue — PPT 模板管理（E5 PPT 模板管理）
  管理员上传 .pptx 模板 / 设为默认 / 删除（内置模板受保护不可删）。
  生成页 GET /ppt/templates 会将「内置映射 + 上传模板」合并展示。
  路由：/admin/ppt-templates（仅 admin）
-->
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getAdminPptTemplates,
  uploadPptTemplate,
  setDefaultPptTemplate,
  deletePptTemplate,
} from '@/api/admin'
import type { PptTemplateAdminItem } from '@/api/admin'

const items = ref<PptTemplateAdminItem[]>([])
const loading = ref(false)
const uploading = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

onMounted(load)

async function load() {
  loading.value = true
  try {
    const res = await getAdminPptTemplates()
    items.value = res.data
  } catch (e: any) {
    ElMessage.error('加载失败：' + e.message)
  } finally {
    loading.value = false
  }
}

function triggerUpload() {
  fileInput.value?.click()
}

async function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  if (!file.name.toLowerCase().endsWith('.pptx')) {
    ElMessage.warning('仅支持 .pptx 模板文件')
    input.value = ''
    return
  }
  uploading.value = true
  try {
    await uploadPptTemplate(file)
    ElMessage.success('模板上传成功')
    await load()
  } catch (e: any) {
    ElMessage.error('上传失败：' + e.message)
  } finally {
    uploading.value = false
    input.value = ''
  }
}

async function handleSetDefault(row: PptTemplateAdminItem) {
  try {
    await setDefaultPptTemplate(row.template_id)
    ElMessage.success('已设为默认模板')
    await load()
  } catch (e: any) {
    ElMessage.error('操作失败：' + e.message)
  }
}

async function handleDelete(row: PptTemplateAdminItem) {
  try {
    await ElMessageBox.confirm(`确认删除模板「${row.name}」？删除后生成页不再展示。`, '删除确认', {
      type: 'warning',
    })
  } catch {
    return
  }
  try {
    await deletePptTemplate(row.template_id)
    ElMessage.success('模板已删除')
    await load()
  } catch (e: any) {
    ElMessage.error('删除失败：' + e.message)
  }
}
</script>

<template>
  <div class="tpl-page">
    <el-card>
      <template #header>
        <div class="header-row">
          <span>PPT 模板管理</span>
          <el-button type="primary" :loading="uploading" @click="triggerUpload">
            上传模板（.pptx）
          </el-button>
          <input
            ref="fileInput"
            type="file"
            accept=".pptx"
            style="display: none"
            @change="onFileChange"
          />
        </div>
      </template>

      <el-table v-loading="loading" :data="items" size="small">
        <el-table-column prop="name" label="模板名称" min-width="160" />
        <el-table-column prop="template_id" label="模板标识" min-width="160" />
        <el-table-column label="来源" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_builtin ? 'info' : 'success'" size="small">
              {{ row.is_builtin ? '内置' : '上传' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="默认" width="80" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.is_default" type="warning" size="small">默认</el-tag>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column label="文件状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="row.file_exists ? 'success' : 'danger'" size="small">
              {{ row.file_exists ? '存在' : '缺失' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="上传时间" width="170" />
        <el-table-column label="操作" width="160" align="center">
          <template #default="{ row }">
            <el-button
              link
              type="primary"
              :disabled="row.is_default"
              @click="handleSetDefault(row)"
            >
              设为默认
            </el-button>
            <el-button link type="danger" :disabled="row.is_builtin" @click="handleDelete(row)">
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.header-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
</style>
