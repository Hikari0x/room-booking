import { API_BASE_URL } from './EnvConfig';
import { User } from './Types';

// V2 状态管理：@ObservedV2 + @Trace 实现细粒度响应式
@ObservedV2
export class Session {
  @Trace token: string = '';
  @Trace user: User | null = null;
  @Trace currentTab: number = 0; // 0=资源 1=预约 2=消息 3=审批 4=看板
  // 后端地址统一由 EnvConfig.ets 配置，上线无需改动本文件
  @Trace baseUrl: string = API_BASE_URL;

  isLoggedIn(): boolean {
    return this.token.length > 0 && this.user !== null;
  }

  isAdmin(): boolean {
    return this.user !== null &&
      (this.user.role === 'admin' || this.user.role === 'super_admin');
  }

  reset(): void {
    this.token = '';
    this.user = null;
    this.currentTab = 0;
  }
}

export const session: Session = new Session();
