<!--
  UserManage.vue — 管理员：用户管理 + 审计日志（C1/C2/D4/D9）
  功能：
    - 用户管理：分页/搜索/筛选，编辑非敏感信息，启用/禁用，角色变更，注册审批（通过/拒绝）
    - 审计日志：按操作类型/操作人/时间筛选，分页查看
  路由：/admin/users（仅 admin 可见入口 + 路由守卫 meta.roles）
-->
<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import {
  getAdminUsers,
  updateAdminUser,
  disableUser,
  enableUser,
  changeUserRole,
  approveUser,
  rejectUser,
  getAuditLogs,
  type AdminUserItem,
  type AuditLogItem,
} from '@/api/admin'

// ---------- Tab ----------
const activeTab = ref('users')

// ---------- 用户管理 ----------
const userList = ref<AdminUserItem[]>([])
const userTotal = ref(0)
const userLoading = ref(false)
const userQuery = reactive({
  page: 1,
  page_size: 10,
  role: undefined as string | undefined,
  is_active: undefined as boolean | undefined,
  search: '',
})

const roleTagType: Record<string, string> = {
  admin: 'danger',
  safety_officer: 'warning',
  employee: 'primary',
}
const approvalText: Record<string, string> = {
  pending: '待审批',
  approved: '已通过',
  rejected: '已拒绝',
}
const approvalTagType: Record<string, string> = {
  pending: 'warning',
  approved: 'success',
  rejected: 'danger',
}

async function loadUsers() {
  userLoading.value = true
  try {
    const res = await getAdminUsers({
      page: userQuery.page,
      page_size: userQuery.page_size,
      role: userQuery.role,
      is_active: userQuery.is_active,
      search: userQuery.search || undefined,
    })
    userList.value = res.data.items
    userTotal.value = res.data.total
  } catch (e: any) {
    ElMessage.error('加载用户列表失败：' + e.message)
  } finally {
    userLoading.value = false
  }
}

function handleSearch() {
  userQuery.page = 1
  loadUsers()
}

function handleReset() {
  userQuery.role = undefined
  userQuery.is_active = undefined
  userQuery.search = ''
  userQuery.page = 1
  loadUsers()
}

// 编辑弹窗
const editVisible = ref(false)
const editFormRef = ref<FormInstance>()
const editForm = reactive({
  id: 0,
  real_name: '',
  department: '',
  phone: '',
  email: '',
})
const editRules: FormRules = {
  real_name: [{ max: 50, message: '真实姓名最长 50 字符', trigger: 'blur' }],
  department: [{ max: 100, message: '部门最长 100 字符', trigger: 'blur' }],
  phone: [{ max: 20, message: '电话最长 20 字符', trigger: 'blur' }],
  email: [
    { type: 'email', message: '邮箱格式不正确', trigger: 'blur' },
    { max: 100, message: '邮箱最长 100 字符', trigger: 'blur' },
  ],
}

function openEdit(row: AdminUserItem) {
  editForm.id = row.id
  editForm.real_name = row.real_name
  editForm.department = row.department || ''
  editForm.phone = row.phone || ''
  editForm.email = row.email || ''
  editVisible.value = true
}

async function submitEdit() {
  if (!editFormRef.value) return
  const valid = await editFormRef.value.validate().catch(() => false)
  if (!valid) return
  try {
    await updateAdminUser(editForm.id, {
      real_name: editForm.real_name || undefined,
      department: editForm.department || undefined,
      phone: editForm.phone || undefined,
      email: editForm.email || undefined,
    })
    ElMessage.success('用户信息已更新')
    editVisible.value = false
    loadUsers()
  } catch (e: any) {
    ElMessage.error(e.message || '更新失败')
  }
}

// 启用/禁用（D3：禁用为敏感操作，需操作人密码二次校验）
async function handleToggleActive(row: AdminUserItem) {
  try {
    if (row.is_active) {
      const { value } = await ElMessageBox.prompt(
        '禁用为敏感操作，请输入你的登录密码进行二次校验',
        `禁用用户 ${row.username}`,
        {
          confirmButtonText: '确认禁用',
          cancelButtonText: '取消',
          inputType: 'password',
          inputPlaceholder: '操作人登录密码',
          inputValidator: (v) => (v && v.length >= 6 ? true : '密码至少 6 位'),
        },
      )
      await disableUser(row.id, value)
      ElMessage.success('账号已禁用')
    } else {
      await enableUser(row.id)
      ElMessage.success('账号已启用')
    }
    loadUsers()
  } catch (e: any) {
    if (e !== 'cancel' && e?.message !== 'cancel') {
      ElMessage.error(e.message || '操作失败')
    }
  }
}

// 角色变更（D3：敏感操作，需操作人密码二次校验）
const roleVisible = ref(false)
const roleForm = reactive({ id: 0, username: '', role: 'employee', verification_password: '' })
function openRole(row: AdminUserItem) {
  roleForm.id = row.id
  roleForm.username = row.username
  roleForm.role = row.role
  roleForm.verification_password = ''
  roleVisible.value = true
}
async function submitRole() {
  if (!roleForm.verification_password || roleForm.verification_password.length < 6) {
    ElMessage.warning('请输入操作人登录密码（至少 6 位）进行二次校验')
    return
  }
  try {
    await changeUserRole(roleForm.id, roleForm.role, roleForm.verification_password)
    ElMessage.success('角色已更新')
    roleVisible.value = false
    loadUsers()
  } catch (e: any) {
    ElMessage.error(e.message || '角色变更失败')
  }
}

// 注册审批（D9）
async function handleApprove(row: AdminUserItem) {
  try {
    await approveUser(row.id)
    ElMessage.success('审批通过')
    loadUsers()
  } catch (e: any) {
    ElMessage.error(e.message || '审批失败')
  }
}
async function handleReject(row: AdminUserItem) {
  try {
    const { value } = await ElMessageBox.prompt('请输入拒绝原因（选填）', `拒绝用户 ${row.username}`, {
      confirmButtonText: '拒绝',
      cancelButtonText: '取消',
      inputValidator: (v) => (v === null || v === '' || v.length <= 200 ? true : '原因最长 200 字'),
    })
    await rejectUser(row.id, value || undefined)
    ElMessage.success('已拒绝该用户')
    loadUsers()
  } catch (e: any) {
    // 用户点击取消时不提示错误
    if (e !== 'cancel' && e?.message !== 'cancel') {
      ElMessage.error(e?.message || '审批失败')
    }
  }
}

// ---------- 审计日志 ----------
const auditList = ref<AuditLogItem[]>([])
const auditTotal = ref(0)
const auditLoading = ref(false)
const auditQuery = reactive({
  page: 1,
  page_size: 10,
  action_type: undefined as string | undefined,
  user_id: undefined as number | undefined,
})

const actionTypeOptions = [
  { label: '角色变更', value: 'user_role_change' },
  { label: '禁用账号', value: 'user_disable' },
  { label: '启用账号', value: 'user_enable' },
  { label: '修改密码', value: 'password_change' },
  { label: '审批通过', value: 'user_approve' },
  { label: '审批拒绝', value: 'user_reject' },
]

async function loadAuditLogs() {
  auditLoading.value = true
  try {
    const res = await getAuditLogs({
      page: auditQuery.page,
      page_size: auditQuery.page_size,
      action_type: auditQuery.action_type,
      user_id: auditQuery.user_id,
    })
    auditList.value = res.data.items
    auditTotal.value = res.data.total
  } catch (e: any) {
    ElMessage.error('加载审计日志失败：' + e.message)
  } finally {
    auditLoading.value = false
  }
}

function handleAuditSearch() {
  auditQuery.page = 1
  loadAuditLogs()
}

function actionTypeText(type: string): string {
  const hit = actionTypeOptions.find((o) => o.value === type)
  return hit ? hit.label : type
}

onMounted(() => {
  document.title = '蜀道安全助手 - 用户管理'
  loadUsers()
})
</script>

<template>
  <div class="admin-page">
    <el-tabs v-model="activeTab" @tab-change="activeTab === 'logs' ? loadAuditLogs() : loadUsers()">
      <!-- ========== Tab 1：用户管理 ========== -->
      <el-tab-pane label="用户管理" name="users">
        <!-- 筛选栏 -->
        <div class="filter-bar">
          <el-input
            v-model="userQuery.search"
            placeholder="用户名/真实姓名"
            clearable
            style="width: 200px"
            @keyup.enter="handleSearch"
          />
          <el-select v-model="userQuery.role" placeholder="角色" clearable style="width: 140px">
            <el-option label="管理员" value="admin" />
            <el-option label="安全员" value="safety_officer" />
            <el-option label="普通员工" value="employee" />
          </el-select>
          <el-select v-model="userQuery.is_active" placeholder="状态" clearable style="width: 120px">
            <el-option label="启用" :value="true" />
            <el-option label="禁用" :value="false" />
          </el-select>
          <el-button type="primary" @click="handleSearch">查询</el-button>
          <el-button @click="handleReset">重置</el-button>
        </div>

        <!-- 用户表格 -->
        <el-table v-loading="userLoading" :data="userList" stripe border>
          <el-table-column prop="id" label="ID" width="60" />
          <el-table-column prop="username" label="用户名" min-width="110" />
          <el-table-column prop="real_name" label="姓名" min-width="90" />
          <el-table-column label="角色" width="100">
            <template #default="{ row }">
              <el-tag :type="roleTagType[row.role] || 'info'">{{ row.role }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="department" label="部门" min-width="110" />
          <el-table-column prop="phone" label="电话" min-width="110" />
          <el-table-column prop="email" label="邮箱" min-width="160" show-overflow-tooltip />
          <el-table-column label="审批状态" width="90">
            <template #default="{ row }">
              <el-tag :type="approvalTagType[row.approval_status] || 'info'">
                {{ approvalText[row.approval_status] || row.approval_status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="账号状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.is_active ? 'success' : 'danger'">
                {{ row.is_active ? '启用' : '禁用' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="last_login" label="最后登录" min-width="150">
            <template #default="{ row }">{{ row.last_login ? new Date(row.last_login).toLocaleString() : '—' }}</template>
          </el-table-column>
          <el-table-column label="操作" width="290" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
              <el-button link type="warning" size="small" @click="openRole(row)">改角色</el-button>
              <el-button
                v-if="row.approval_status === 'pending'"
                link type="success" size="small" @click="handleApprove(row)"
              >通过</el-button>
              <el-button
                v-if="row.approval_status === 'pending'"
                link type="danger" size="small" @click="handleReject(row)"
              >拒绝</el-button>
              <el-button
                link :type="row.is_active ? 'danger' : 'success'" size="small"
                @click="handleToggleActive(row)"
              >{{ row.is_active ? '禁用' : '启用' }}</el-button>
            </template>
          </el-table-column>
        </el-table>

        <!-- 分页 -->
        <el-pagination
          v-model:current-page="userQuery.page"
          v-model:page-size="userQuery.page_size"
          :total="userTotal"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          class="pager"
          @current-change="loadUsers"
          @size-change="handleSearch"
        />
      </el-tab-pane>

      <!-- ========== Tab 2：审计日志 ========== -->
      <el-tab-pane label="审计日志" name="logs">
        <div class="filter-bar">
          <el-select v-model="auditQuery.action_type" placeholder="操作类型" clearable style="width: 160px">
            <el-option v-for="o in actionTypeOptions" :key="o.value" :label="o.label" :value="o.value" />
          </el-select>
          <el-input-number v-model="auditQuery.user_id" :min="1" placeholder="操作人ID" controls-position="right" style="width: 160px" />
          <el-button type="primary" @click="handleAuditSearch">查询</el-button>
        </div>

        <el-table v-loading="auditLoading" :data="auditList" stripe border>
          <el-table-column prop="id" label="ID" width="60" />
          <el-table-column prop="operator_name" label="操作人" min-width="100">
            <template #default="{ row }">{{ row.operator_name || `#${row.user_id}` }}</template>
          </el-table-column>
          <el-table-column label="操作类型" width="110">
            <template #default="{ row }">{{ actionTypeText(row.action_type) }}</template>
          </el-table-column>
          <el-table-column prop="target_type" label="目标类型" width="100" />
          <el-table-column prop="target_id" label="目标ID" width="80" />
          <el-table-column label="详情" min-width="240">
            <template #default="{ row }">
              <span class="detail-text">{{ row.details ? JSON.stringify(row.details) : '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="ip_address" label="IP" width="120" />
          <el-table-column label="时间" width="160">
            <template #default="{ row }">{{ row.created_at ? new Date(row.created_at).toLocaleString() : '—' }}</template>
          </el-table-column>
        </el-table>

        <el-pagination
          v-model:current-page="auditQuery.page"
          v-model:page-size="auditQuery.page_size"
          :total="auditTotal"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          class="pager"
          @current-change="loadAuditLogs"
          @size-change="handleAuditSearch"
        />
      </el-tab-pane>
    </el-tabs>

    <!-- 编辑用户弹窗 -->
    <el-dialog v-model="editVisible" title="编辑用户" width="480px">
      <el-form ref="editFormRef" :model="editForm" :rules="editRules" label-width="90px">
        <el-form-item label="真实姓名" prop="real_name">
          <el-input v-model="editForm.real_name" maxlength="50" />
        </el-form-item>
        <el-form-item label="所属部门" prop="department">
          <el-input v-model="editForm.department" maxlength="100" />
        </el-form-item>
        <el-form-item label="联系电话" prop="phone">
          <el-input v-model="editForm.phone" maxlength="20" />
        </el-form-item>
        <el-form-item label="电子邮箱" prop="email">
          <el-input v-model="editForm.email" maxlength="100" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" @click="submitEdit">保存</el-button>
      </template>
    </el-dialog>

    <!-- 角色变更弹窗（D3：敏感操作，需操作人密码二次校验） -->
    <el-dialog v-model="roleVisible" :title="`修改角色：${roleForm.username}`" width="380px">
      <el-select v-model="roleForm.role" style="width: 100%">
        <el-option label="普通员工" value="employee" />
        <el-option label="安全员" value="safety_officer" />
        <el-option label="管理员" value="admin" />
      </el-select>
      <el-input
        v-model="roleForm.verification_password"
        type="password"
        show-password
        placeholder="操作人登录密码（二次校验）"
        style="margin-top: 12px"
      />
      <template #footer>
        <el-button @click="roleVisible = false">取消</el-button>
        <el-button type="primary" @click="submitRole">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.admin-page {
  padding: 16px;
}
.filter-bar {
  display: flex;
  gap: 10px;
  margin-bottom: 14px;
  flex-wrap: wrap;
}
.pager {
  margin-top: 14px;
  justify-content: flex-end;
}
.detail-text {
  font-size: 12px;
  color: #666;
  word-break: break-all;
}
</style>
