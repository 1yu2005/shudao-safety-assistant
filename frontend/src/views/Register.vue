<!-- Register.vue — 注册页（B1）
  职责：用户填写用户名/真实姓名/密码等信息完成注册。
  要点：
    - 表单字段与后端 RegisterRequest 对齐（real_name 必填，department/phone/email 选填）
    - 确认密码二次校验（自定义 validator）；loading 防止重复提交
    - 成功后按是否返回 token 决定跳转（注册即登录 / 等待审批）；失败保留表单内容便于修改 -->
<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { User, Lock, Phone, Message } from '@element-plus/icons-vue'
import { useAuthStore } from '@/store/auth'

const router = useRouter()
const authStore = useAuthStore()

const formRef = ref<FormInstance>()
const loading = ref(false)

const form = reactive({
  username: '',
  real_name: '',
  password: '',
  confirm_password: '',
  department: '',
  phone: '',
  email: '',
})

const rules: FormRules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 3, max: 50, message: '用户名长度 3-50 字符', trigger: 'blur' },
  ],
  real_name: [
    { required: true, message: '请输入真实姓名', trigger: 'blur' },
    { max: 50, message: '真实姓名最长 50 字符', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 6, max: 128, message: '密码长度 6-128 字符', trigger: 'blur' },
  ],
  confirm_password: [
    { required: true, message: '请再次输入密码', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value !== form.password) {
          callback(new Error('两次输入的密码不一致'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
  department: [{ max: 100, message: '部门最长 100 字符', trigger: 'blur' }],
  phone: [{ max: 20, message: '电话最长 20 字符', trigger: 'blur' }],
  email: [
    { type: 'email', message: '邮箱格式不正确', trigger: 'blur' },
    { max: 100, message: '邮箱最长 100 字符', trigger: 'blur' },
  ],
}

onMounted(() => {
  document.title = '蜀道安全助手 - 注册'
})

async function handleRegister() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  try {
    const data = await authStore.register({
      username: form.username,
      password: form.password,
      real_name: form.real_name,
      department: form.department || undefined,
      phone: form.phone || undefined,
      email: form.email || undefined,
    })
    if (data?.access_token) {
      // 审批关闭：注册即登录
      ElMessage.success('注册成功，已自动登录')
      router.push('/')
    } else {
      // 启用审批（D9）：注册成功但需管理员审批，回到登录页等待
      ElMessage.success('注册成功，请等待管理员审批后登录')
      router.push('/login')
    }
  } catch (error: any) {
    // 后端业务错误已在 request.ts 拦截器弹出，这里兜底
    ElMessage.error(error.message || '注册失败')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="register-container">
    <el-card class="register-card">
      <div class="register-brand">
        <img src="@/assets/hero.png" alt="Logo" class="register-logo" />
        <h1 class="register-title">注册账号</h1>
        <p class="register-slogan">加入蜀道安全助手，共建安全生产环境</p>
      </div>
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        class="register-form"
        label-position="top"
        @keyup.enter="handleRegister"
      >
        <el-form-item prop="username">
          <el-input
            v-model="form.username"
            placeholder="用户名（3-50 字符）"
            :prefix-icon="User"
            size="large"
          />
        </el-form-item>
        <el-form-item prop="real_name">
          <el-input
            v-model="form.real_name"
            placeholder="真实姓名"
            size="large"
          />
        </el-form-item>
        <el-form-item prop="password">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="密码（至少 6 位）"
            :prefix-icon="Lock"
            size="large"
            show-password
          />
        </el-form-item>
        <el-form-item prop="confirm_password">
          <el-input
            v-model="form.confirm_password"
            type="password"
            placeholder="确认密码"
            :prefix-icon="Lock"
            size="large"
            show-password
          />
        </el-form-item>
        <el-form-item prop="department">
          <el-input
            v-model="form.department"
            placeholder="所属部门（选填）"
            size="large"
          />
        </el-form-item>
        <el-form-item prop="phone">
          <el-input
            v-model="form.phone"
            placeholder="联系电话（选填）"
            :prefix-icon="Phone"
            size="large"
          />
        </el-form-item>
        <el-form-item prop="email">
          <el-input
            v-model="form.email"
            placeholder="电子邮箱（选填）"
            :prefix-icon="Message"
            size="large"
          />
        </el-form-item>
        <el-form-item>
          <el-button
            type="primary"
            size="large"
            :loading="loading"
            class="register-btn"
            @click="handleRegister"
          >
            注 册
          </el-button>
        </el-form-item>
      </el-form>
      <div class="register-footer">
        <span class="register-tip">已有账号？</span>
        <el-link type="primary" @click="router.push('/login')">返回登录</el-link>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.register-container {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #1f3a5f 0%, #2c5f8a 100%);
  padding: 24px 0;
}
.register-card {
  width: 420px;
  padding: 16px 20px;
}
.register-brand {
  text-align: center;
  margin-bottom: 20px;
}
.register-logo {
  width: 56px;
  height: 56px;
}
.register-title {
  margin: 8px 0 4px;
  font-size: 20px;
}
.register-slogan {
  margin: 0;
  color: #909399;
  font-size: 13px;
}
.register-btn {
  width: 100%;
}
.register-footer {
  text-align: center;
  margin-top: 8px;
}
.register-tip {
  color: #909399;
  font-size: 14px;
  margin-right: 4px;
}
</style>
