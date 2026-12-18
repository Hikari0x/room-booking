import { promptAction } from '@kit.ArkUI';
import { Api } from '../service/Api';
import { ApiError, OccupancyItem, Stats } from '../model/Types';

@ComponentV2
export struct StatsView {
  @Local stats: Stats | null = null;
  @Local loading: boolean = true;

  async aboutToAppear(): Promise<void> {
    await this.load();
  }

  async load(): Promise<void> {
    this.loading = true;
    try {
      this.stats = await Api.stats(30);
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    } finally {
      this.loading = false;
    }
  }

  @Builder
  metricCard(label: string, value: number, color: string) {
    Column() {
      Text(value.toString()).fontSize(24).fontWeight(FontWeight.Bold).fontColor(color);
      Text(label).fontSize(12).fontColor('#888888').margin({ top: 4 });
    }
    .width('30%').padding(12).backgroundColor('#FFFFFF')
      .borderRadius(10).alignItems(HorizontalAlign.Center);
  }

  build() {
    Column() {
      Row() {
        Text('数据看板').fontSize(22).fontWeight(FontWeight.Bold);
        Blank();
        Text('近 30 天').fontSize(12).fontColor('#888888');
      }.width('100%').padding({ left: 20, right: 20, top: 16, bottom: 12 });

      if (this.loading) {
        LoadingProgress().width(40).height(40).margin({ top: 60 });
      } else if (this.stats === null) {
        Text('加载失败').fontSize(14).fontColor('#999999').margin({ top: 60 });
      } else {
        Scroll() {
          Column() {
            Text('预约总览').fontSize(15).fontWeight(FontWeight.Medium)
              .alignSelf(ItemAlign.Start).margin({ bottom: 10 });
            Row({ space: 8 }) {
              this.metricCard('总预约', this.stats.summary.total_reservations, '#4054C8');
              this.metricCard('已通过', this.stats.summary.approved, '#0B8A72');
              this.metricCard('待审批', this.stats.summary.pending, '#B26A00');
            }.width('100%');
            Row({ space: 8 }) {
              this.metricCard('已驳回', this.stats.summary.rejected, '#C0392B');
              this.metricCard('候补中', this.stats.summary.waitlisted, '#7A4FB3');
              this.metricCard('活跃用户', this.stats.summary.active_users, '#333333');
            }.width('100%').margin({ top: 8 });

            Text('资源占用率').fontSize(15).fontWeight(FontWeight.Medium)
              .alignSelf(ItemAlign.Start).margin({ top: 24, bottom: 10 });
            ForEach(this.stats.occupancy, (item: OccupancyItem) => {
              Column() {
                Row() {
                  Text(item.resource_name).fontSize(14).fontWeight(FontWeight.Medium).layoutWeight(1);
                  Text(`${item.occupancy_rate}%`).fontSize(13).fontColor('#4054C8');
                }.width('100%');
                Row() {
                  Progress({ value: item.occupancy_rate, total: 100, type: ProgressType.Linear })
                    .width('100%').height(8).color('#4054C8');
                }.width('100%').margin({ top: 8 });
                Text(`已用 ${item.approved_hours} / 开放 ${item.total_open_hours} 小时`)
                  .fontSize(11).fontColor('#999999').alignSelf(ItemAlign.Start).margin({ top: 4 });
              }
              .width('100%').padding(14).backgroundColor('#FFFFFF')
                .borderRadius(10).margin({ bottom: 8 }).alignItems(HorizontalAlign.Start);
            });
          }
          .width('100%').padding({ left: 20, right: 20, bottom: 20 })
          .alignItems(HorizontalAlign.Start);
        }.width('100%').layoutWeight(1);
      }
    }
    .width('100%').height('100%').backgroundColor('#F5F6FA');
  }
}
