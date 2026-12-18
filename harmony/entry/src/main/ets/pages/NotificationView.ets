import { promptAction } from '@kit.ArkUI';
import { Api } from '../service/Api';
import { TimeUtil } from '../service/TimeUtil';
import { ApiError, Notification } from '../model/Types';

@ComponentV2
export struct NotificationView {
  @Local items: Notification[] = [];
  @Local loading: boolean = true;
  @Local unread: number = 0;

  async aboutToAppear(): Promise<void> {
    await this.load();
  }

  async load(): Promise<void> {
    this.loading = true;
    try {
      this.items = await Api.notifications();
      this.unread = await Api.unreadCount();
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    } finally {
      this.loading = false;
    }
  }

  async open(item: Notification): Promise<void> {
    if (item.is_read) {
      return;
    }
    try {
      await Api.markNotificationRead(item.id);
      item.is_read = true;
      this.unread = this.unread > 0 ? this.unread - 1 : 0;
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    }
  }

  async markAll(): Promise<void> {
    try {
      await Api.markAllNotificationsRead();
      await this.load();
      promptAction.showToast({ message: '已全部标为已读' });
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    }
  }

  build() {
    Column() {
      Row() {
        Text('消息通知').fontSize(22).fontWeight(FontWeight.Bold);
        Blank();
        if (this.unread > 0) {
          Text(`未读 ${this.unread}`).fontSize(13).fontColor('#C0392B')
            .backgroundColor('#FDECEA').padding({ left: 10, right: 10, top: 4, bottom: 4 })
            .borderRadius(12);
        }
      }.width('100%').padding({ left: 20, right: 20, top: 16, bottom: 8 });

      if (this.unread > 0) {
        Text('全部标为已读').fontSize(13).fontColor('#4054C8')
          .alignSelf(ItemAlign.End).margin({ right: 20, bottom: 8 })
          .onClick(() => { this.markAll(); });
      }

      if (this.loading) {
        LoadingProgress().width(40).height(40).margin({ top: 60 });
      } else if (this.items.length === 0) {
        Column() {
          Text('暂无通知').fontSize(14).fontColor('#999999').margin({ top: 60 });
        };
      } else {
        List({ space: 10 }) {
          ForEach(this.items, (item: Notification) => {
            ListItem() {
              Row() {
                Column() {
                  Row() {
                    Text(item.title).fontSize(15).fontWeight(FontWeight.Medium).layoutWeight(1);
                    if (!item.is_read) {
                      Circle({ width: 8, height: 8 }).fill('#C0392B').margin({ left: 8 });
                    }
                  }.width('100%');
                  Text(item.content).fontSize(13).fontColor('#666666')
                    .alignSelf(ItemAlign.Start).margin({ top: 6 });
                  Text(TimeUtil.format(item.created_at_ms)).fontSize(11).fontColor('#AAAAAA')
                    .alignSelf(ItemAlign.Start).margin({ top: 6 });
                }.layoutWeight(1).alignItems(HorizontalAlign.Start);
              }
              .width('100%').padding(14).backgroundColor('#FFFFFF')
                .borderRadius(12).border({ width: 1, color: '#E8E8E8' });
            }
            .onClick(() => { this.open(item); });
          }, (item: Notification) => item.id.toString());
        }
        .width('100%').layoutWeight(1).padding({ left: 20, right: 20, bottom: 12 });
      }
    }
    .width('100%').height('100%').backgroundColor('#F5F6FA');
  }
}
