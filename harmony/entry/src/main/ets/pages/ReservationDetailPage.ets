import { promptAction } from '@kit.ArkUI';
import { Api } from '../service/Api';
import { TimeUtil } from '../service/TimeUtil';
import { session } from '../model/Session';
import { ApiError, Reservation, statusText } from '../model/Types';

@ComponentV2
export struct ReservationDetailPage {
  @Param stack: NavPathStack = new NavPathStack();
  @Param reservationId: number = 0;
  @Local detail: Reservation | null = null;
  @Local loading: boolean = true;

  async aboutToAppear(): Promise<void> {
    try {
      const all = await Api.myReservations();
      const found = all.find((r: Reservation) => r.id === this.reservationId);
      this.detail = found ?? null;
      if (this.detail === null && session.isAdmin()) {
        const reviewed = await Api.listApprovals();
        this.detail = reviewed.find((r: Reservation) => r.id === this.reservationId) ?? null;
      }
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    } finally {
      this.loading = false;
    }
  }

  async cancel(): Promise<void> {
    if (this.detail === null) {
      return;
    }
    try {
      await Api.cancelReservation(this.detail.id);
      promptAction.showToast({ message: '已取消预约' });
      this.stack.pop();
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    }
  }

  statusColor(status: string): string {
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
      if (this.loading) {
        LoadingProgress().width(40).height(40).margin({ top: 60 });
      } else if (this.detail === null) {
        Text('预约不存在').fontSize(14).fontColor('#999999').margin({ top: 60 });
      } else {
        Scroll() {
          Column() {
            Row() {
              Text('预约详情').fontSize(20).fontWeight(FontWeight.Bold).layoutWeight(1);
              Text(statusText(this.detail.status)).fontSize(13).fontColor('#FFFFFF')
                .backgroundColor(this.statusColor(this.detail.status))
                .padding({ left: 10, right: 10, top: 4, bottom: 4 }).borderRadius(6);
            }.width('100%');

            this.infoRow('资源', this.detail.resource_name);
            this.infoRow('申请人', this.detail.applicant_name);
            this.infoRow('开始时间', TimeUtil.format(this.detail.start_ms));
            this.infoRow('结束时间', TimeUtil.format(this.detail.end_ms));
            this.infoRow('时长', TimeUtil.duration(this.detail.start_ms, this.detail.end_ms));
            this.infoRow('提交时间', TimeUtil.format(this.detail.created_at_ms));
            if (this.detail.note.length > 0) {
              this.infoRow('用途说明', this.detail.note);
            }
            if (this.detail.reason.length > 0) {
              this.infoRow('驳回原因', this.detail.reason);
            }

            if (this.detail.status === 'pending' || this.detail.status === 'approved' ||
                this.detail.status === 'waitlisted') {
              Button('取消预约')
                .width('100%').height(44).fontSize(16)
                .backgroundColor('#C0392B').margin({ top: 32 })
                .onClick(() => { this.cancel(); });
            }
          }
          .width('100%').padding(20).alignItems(HorizontalAlign.Start)
          .backgroundColor('#FFFFFF').borderRadius(12)
          .margin({ top: 16, left: 16, right: 16 });
        }.width('100%').layoutWeight(1);
      }
    }
    .width('100%').height('100%').backgroundColor('#F5F6FA');
  }

  @Builder
  infoRow(label: string, value: string): void {
    Row() {
      Text(label).fontSize(14).fontColor('#888888').width(90);
      Text(value).fontSize(14).fontColor('#333333').layoutWeight(1);
    }
    .width('100%').padding({ top: 12, bottom: 12 })
    .border({ width: { bottom: 1 }, color: '#F0F0F0' });
  }
}
