import { promptAction } from '@kit.ArkUI';
import { Api } from '../service/Api';
import { TimeUtil } from '../service/TimeUtil';
import { ApiError, Reservation, ReservationStatus, statusText } from '../model/Types';

const TABS: (ReservationStatus | null)[] = [null, 'pending', 'waitlisted', 'approved', 'rejected', 'cancelled'];
const TAB_LABELS: string[] = ['全部', '待审批', '候补中', '已通过', '已驳回', '已取消'];

@ComponentV2
export struct ReservationListView {
  @Param stack: NavPathStack = new NavPathStack();
  @Local selectedTab: number = 0;
  @Local reservations: Reservation[] = [];
  @Local loading: boolean = true;

  async aboutToAppear(): Promise<void> {
    await this.load();
  }

  async load(): Promise<void> {
    this.loading = true;
    try {
      this.reservations = await Api.myReservations(TABS[this.selectedTab] ?? undefined);
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    } finally {
      this.loading = false;
    }
  }

  statusColor(status: ReservationStatus): string {
    switch (status) {
      case 'pending': return '#B26A00';
      case 'waitlisted': return '#7A4FB3';
      case 'approved': return '#0B8A72';
      case 'rejected': return '#C0392B';
      default: return '#888888';
    }
  }

  build() {
    Column() {
      Row() {
        Text('我的预约').fontSize(22).fontWeight(FontWeight.Bold);
      }.width('100%').padding({ left: 20, right: 20, top: 16, bottom: 12 });

      Scroll() {
        Row({ space: 8 }) {
          ForEach(TAB_LABELS, (label: string, idx: number) => {
            Text(label)
              .fontSize(13)
              .fontColor(this.selectedTab === idx ? '#FFFFFF' : '#555555')
              .backgroundColor(this.selectedTab === idx ? '#4054C8' : '#FFFFFF')
              .padding({ left: 14, right: 14, top: 6, bottom: 6 }).borderRadius(16)
              .onClick(() => {
                this.selectedTab = idx;
                this.load();
              });
          });
        }.padding({ left: 20, right: 20, bottom: 12 });
      }.scrollable(ScrollDirection.Horizontal);

      if (this.loading) {
        LoadingProgress().width(40).height(40).margin({ top: 60 });
      } else if (this.reservations.length === 0) {
        Column() {
          Text('该状态下暂无预约').fontSize(14).fontColor('#999999').margin({ top: 60 });
        };
      } else {
        List({ space: 12 }) {
          ForEach(this.reservations, (item: Reservation) => {
            ListItem() {
              Column() {
                Row() {
                  Text(item.resource_name).fontSize(16).fontWeight(FontWeight.Medium).layoutWeight(1);
                  Text(statusText(item.status)).fontSize(12).fontColor('#FFFFFF')
                    .backgroundColor(this.statusColor(item.status))
                    .padding({ left: 8, right: 8, top: 3, bottom: 3 }).borderRadius(4);
                }.width('100%');
                Row() {
                  Text(TimeUtil.format(item.start_ms)).fontSize(13).fontColor('#444444');
                  Text(' → ').fontSize(13).fontColor('#AAAAAA');
                  Text(TimeUtil.format(item.end_ms)).fontSize(13).fontColor('#444444');
                }.width('100%').margin({ top: 8 });
                Text(`时长 ${((item.end_ms - item.start_ms) / 3600000).toFixed(1)} 小时`)
                  .fontSize(12).fontColor('#888888').alignSelf(ItemAlign.Start).margin({ top: 6 });
                if (item.reason.length > 0) {
                  Text(`驳回原因：${item.reason}`).fontSize(12).fontColor('#C0392B')
                    .alignSelf(ItemAlign.Start).margin({ top: 6 });
                }
              }
              .width('100%').padding(16).backgroundColor('#FFFFFF')
              .borderRadius(12).border({ width: 1, color: '#E8E8E8' })
              .alignItems(HorizontalAlign.Start);
            }
            .onClick(() => {
              this.stack.pushPath({ name: 'reservationDetail', param: item.id });
            });
          }, (item: Reservation) => item.id.toString());
        }
        .width('100%').layoutWeight(1).padding({ left: 20, right: 20 });
      }
    }
    .width('100%').height('100%').backgroundColor('#F5F6FA');
  }
}
