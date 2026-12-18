import { promptAction } from '@kit.ArkUI';
import { Api } from '../service/Api';
import { TimeUtil } from '../service/TimeUtil';
import { ApiError, Reservation, ReservationStatus } from '../model/Types';

@ComponentV2
export struct ApprovalView {
  @Local pending: Reservation[] = [];
  @Local reviewed: Reservation[] = [];
  @Local loading: boolean = true;
  @Local showReviewed: boolean = false;

  async aboutToAppear(): Promise<void> {
    await this.load();
  }

  async load(): Promise<void> {
    this.loading = true;
    try {
      this.pending = await Api.listApprovals('pending');
      this.reviewed = await Api.listApprovals();
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    } finally {
      this.loading = false;
    }
  }

  async approve(id: number): Promise<void> {
    try {
      await Api.approve(id);
      promptAction.showToast({ message: '已通过' });
      await this.load();
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    }
  }

  async reject(id: number): Promise<void> {
    promptAction.showDialog({
      title: '驳回申请',
      message: '请输入驳回原因',
      buttons: [{ text: '取消', color: '#888888' }, { text: '确认驳回', color: '#C0392B' }]
    }, (err, data) => {
      if (!err && data.index === 1) {
        // 简化：使用固定原因；完整版可接 TextInput 自定义
        this.doReject(id, '管理员驳回申请');
      }
    });
  }

  async doReject(id: number, reason: string): Promise<void> {
    try {
      await Api.reject(id, reason);
      promptAction.showToast({ message: '已驳回' });
      await this.load();
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    }
  }

  build() {
    Column() {
      Row() {
        Text('审批中心').fontSize(22).fontWeight(FontWeight.Bold);
        Blank();
        Text(`待办 ${this.pending.length}`).fontSize(13).fontColor('#C0392B')
          .backgroundColor('#FDECEA').padding({ left: 10, right: 10, top: 4, bottom: 4 }).borderRadius(12);
      }.width('100%').padding({ left: 20, right: 20, top: 16, bottom: 12 });

      Row({ space: 8 }) {
        Text('待审批').fontSize(13).fontColor(!this.showReviewed ? '#FFFFFF' : '#555555')
          .backgroundColor(!this.showReviewed ? '#4054C8' : '#FFFFFF')
          .padding({ left: 14, right: 14, top: 6, bottom: 6 }).borderRadius(16)
          .onClick(() => { this.showReviewed = false; });
        Text('审批记录').fontSize(13).fontColor(this.showReviewed ? '#FFFFFF' : '#555555')
          .backgroundColor(this.showReviewed ? '#4054C8' : '#FFFFFF')
          .padding({ left: 14, right: 14, top: 6, bottom: 6 }).borderRadius(16)
          .onClick(() => { this.showReviewed = true; });
      }.width('100%').padding({ left: 20, right: 20, bottom: 12 });

      if (this.loading) {
        LoadingProgress().width(40).height(40).margin({ top: 60 });
      } else if (!this.showReviewed) {
        if (this.pending.length === 0) {
          Text('暂无待审批申请').fontSize(14).fontColor('#999999').margin({ top: 60 });
        } else {
          List({ space: 12 }) {
            ForEach(this.pending, (item: Reservation) => {
              ListItem() {
                Column() {
                  Text(item.resource_name).fontSize(16).fontWeight(FontWeight.Medium)
                    .alignSelf(ItemAlign.Start);
                  Text(`申请人：${item.applicant_name}`).fontSize(13).fontColor('#666666')
                    .alignSelf(ItemAlign.Start).margin({ top: 6 });
                  Text(TimeUtil.format(item.start_ms) + ' → ' + TimeUtil.format(item.end_ms))
                    .fontSize(13).fontColor('#444444').alignSelf(ItemAlign.Start).margin({ top: 4 });
                  if (item.note.length > 0) {
                    Text(`用途：${item.note}`).fontSize(12).fontColor('#888888')
                      .alignSelf(ItemAlign.Start).margin({ top: 4 });
                  }
                  Row({ space: 10 }) {
                    Button('通过').fontSize(14).backgroundColor('#0B8A72')
                      .onClick(() => { this.approve(item.id); });
                    Button('驳回').fontSize(14).backgroundColor('#C0392B')
                      .onClick(() => { this.reject(item.id); });
                  }.width('100%').margin({ top: 12 });
                }.width('100%').padding(16).backgroundColor('#FFFFFF')
                  .borderRadius(12).border({ width: 1, color: '#E8E8E8' })
                  .alignItems(HorizontalAlign.Start);
              }
            }, (item: Reservation) => item.id.toString());
          }.width('100%').layoutWeight(1).padding({ left: 20, right: 20 });
        }
      } else {
        if (this.reviewed.length === 0) {
          Text('暂无审批记录').fontSize(14).fontColor('#999999').margin({ top: 60 });
        } else {
          List({ space: 12 }) {
            ForEach(this.reviewed, (item: Reservation) => {
              ListItem() {
                Column() {
                  Row() {
                    Text(item.resource_name).fontSize(15).fontWeight(FontWeight.Medium).layoutWeight(1);
                    Text(item.status === 'approved' ? '已通过' : item.status === 'rejected' ? '已驳回' : '其他')
                      .fontSize(12).fontColor(item.status === 'approved' ? '#0B8A72' : '#C0392B');
                  }.width('100%');
                  Text(`${item.applicant_name} · ${TimeUtil.format(item.start_ms)}`)
                    .fontSize(12).fontColor('#888888').alignSelf(ItemAlign.Start).margin({ top: 6 });
                  if (item.reason.length > 0) {
                    Text(`原因：${item.reason}`).fontSize(12).fontColor('#C0392B')
                      .alignSelf(ItemAlign.Start).margin({ top: 4 });
                  }
                }.width('100%').padding(14).backgroundColor('#FFFFFF')
                  .borderRadius(12).border({ width: 1, color: '#E8E8E8' })
                  .alignItems(HorizontalAlign.Start);
              }
            }, (item: Reservation) => item.id.toString());
          }.width('100%').layoutWeight(1).padding({ left: 20, right: 20 });
        }
      }
    }
    .width('100%').height('100%').backgroundColor('#F5F6FA');
  }
}
