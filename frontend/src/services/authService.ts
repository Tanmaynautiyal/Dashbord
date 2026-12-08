import { api } from './api'

export interface User {
  id: string
  name: string
  email: string
  role: string
  is_active: boolean
  created_at: string
}

export interface LoginResponse {
  message: string
  access_token: string
  user: User
}

export interface RegisterOtpResponse {
  message: string
  email: string
}

export interface ForgotPasswordResponse {
  message: string
  email: string
}

export const authService = {
  async login(email: string, password: string): Promise<LoginResponse> {
    const { data } = await api.post<LoginResponse>('/auth/login', { email, password })
    return data
  },

  async requestRegisterOtp(name: string, email: string, password: string): Promise<RegisterOtpResponse> {
    const { data } = await api.post<RegisterOtpResponse>('/auth/register-otp', { name, email, password })
    return data
  },

  async verifyRegisterOtp(email: string, otp: string): Promise<LoginResponse> {
    const { data } = await api.post<LoginResponse>('/auth/verify-registration-otp', { email, otp })
    return data
  },

  async forgotPassword(email: string): Promise<ForgotPasswordResponse> {
    const { data } = await api.post<ForgotPasswordResponse>('/auth/forgot-password', { email })
    return data
  },

  async resetPassword(email: string, otp: string, new_password: string): Promise<{ message: string }> {
    const { data } = await api.post<{ message: string }>('/auth/reset-password', {
      email,
      otp,
      new_password,
    })
    return data
  },

  async changePassword(current_password: string, new_password: string): Promise<LoginResponse> {
    const { data } = await api.post<LoginResponse>('/auth/change-password', {
      current_password,
      new_password,
    })
    return data
  },

  async getEmailStatus(): Promise<{ configured: boolean }> {
    const { data } = await api.get<{ configured: boolean }>('/auth/email-status')
    return data
  },

  async testEmail(): Promise<{ message: string }> {
    const { data } = await api.post<{ message: string }>('/settings/email/test')
    return data
  },

  async getMe(): Promise<User> {
    const { data } = await api.get<User>('/auth/me')
    return data
  },
}
