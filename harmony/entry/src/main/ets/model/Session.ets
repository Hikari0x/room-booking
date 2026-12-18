import { User } from './Types';

// V2 状态管理：@ObservedV2 + @Trace 实现细粒度响应式
@ObservedV2
export class Session {
  @Trace token: string = '';
  @Trace user: User | null = null;
  @Trace currentTab: number = 0; // 0=资源 1=预约 2=消息 3=审批 4=看板
  // 后端地址：真机调试时改成电脑局域网 IP， emulator 可用 10.0.2.2
  @Trace baseUrl: string = 'http://127.0.0.1:8000';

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
