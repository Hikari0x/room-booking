import { promptAction } from '@kit.ArkUI';
import { session, Session } from '../model/Session';
import { Api } from '../service/Api';
import { ApiError, LoginResult } from '../model/Types';

interface DemoAccount {
  username: string;
  label: string;
  role: string;
  desc: string;
}

@ComponentV2
export struct LoginView {
  @Param onSuccess: () => void = () => {};
  @Local logging: string = '';
  @Local bound: Session = session;
  private accounts: DemoAccount[] = [
    { username: 'admin', label: '王管理员', role: '管理员', desc: '审批本人负责资源的预约' },
    { username: 'liming', label: '李明同学', role: '申请人', desc: '浏览资源、提交预约、查看状态' },
    { username: 'zhanghua', label: '张华同学', role: '申请人', desc: '浏览资源、提交预约、查看状态' }
  ];

  async doLogin(username: string): Promise<void> {
    this.logging = username;
    try {
      const result: LoginResult = await Api.login(username, '123456');
      session.token = result.access_token;
      session.user = result.user;
      promptAction.showToast({ message: `欢迎，${result.user.name}` });
      this.onSuccess();
    } catch (e) {
      const err = e as ApiError;
      promptAction.showToast({ message: err.message ?? '登录失败' });
    } finally {
      this.logging = '';
    }
  }

  build() {
    Column() {
      Column() {
        Text('校园资源预约').fontSize(30).fontWeight(FontWeight.Bold).fontColor('#FFFFFF');
        Text('教室 · 实验室 · 会议室 · 设备')
          .fontSize(14).fontColor('#E0E7FF').margin({ top: 8 });
      }
      .width('100%').padding(28)
      .backgroundColor('#4054C8');

      Text('选择演示账号一键登录').fontSize(16).fontWeight(FontWeight.Medium)
        .margin({ top: 32, bottom: 8 }).alignSelf(ItemAlign.Start).padding({ left: 24 });

      List({ space: 12 }) {
        ForEach(this.accounts, (account: DemoAccount) => {
          ListItem() {
            Row() {
              Column() {
                Text(account.label).fontSize(17).fontWeight(FontWeight.Medium);
                Text(account.desc).fontSize(12).fontColor('#888888').margin({ top: 4 });
              }.layoutWeight(1).alignItems(HorizontalAlign.Start);
              Text(account.role)
                .fontSize(12)
                .fontColor(account.role === '管理员' ? '#4054C8' : '#666666')
                .backgroundColor(account.role === '管理员' ? '#EEF0FF' : '#F2F2F2')
                .padding({ left: 10, right: 10, top: 4, bottom: 4 }).borderRadius(12);
            }
            .width('100%').padding(16).backgroundColor('#FFFFFF')
            .borderRadius(12).border({ width: 1, color: '#E8E8E8' });
          }
          .onClick(() => { this.doLogin(account.username); })
          .opacity(this.logging === account.username ? 0.6 : 1.0);
        }, (account: DemoAccount) => account.username);
      }
      .width('100%').layoutWeight(1).padding({ left: 20, right: 20 });

      Text('演示账号密码统一为 123456').fontSize(12).fontColor('#AAAAAA').margin({ bottom: 24 });
    }
    .width('100%').height('100%').backgroundColor('#F5F6FA');
  }
}
