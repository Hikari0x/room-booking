import { promptAction } from '@kit.ArkUI';
import { Api } from '../service/Api';
import { TimeUtil } from '../service/TimeUtil';
import { ApiError, BusySlot, Resource } from '../model/Types';

@ComponentV2
export struct CreateReservationPage {
  @Param stack: NavPathStack = new NavPathStack();
  @Param resourceId: number = 0;
  @Local resource: Resource | null = null;
  @Local dayOffset: number = 1;
  @Local startHour: number = 9;
  @Local endHour: number = 10;
  @Local note: string = '';
  @Local allowWaitlist: boolean = false;
  @Local busy: BusySlot[] = [];
  @Local errorMsg: string = '';
  @Local submitting: boolean = false;

  async aboutToAppear(): Promise<void> {
    try {
      this.resource = await Api.getResource(this.resourceId);
      await this.loadBusy();
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    }
  }

  async loadBusy(): Promise<void> {
    if (this.resource === null) {
      return;
    }
    const from = TimeUtil.beijingDayHourMs(this.dayOffset, 0);
    const to = TimeUtil.beijingDayHourMs(this.dayOffset, 24);
    try {
      const detail = await Api.getResource(this.resource.id);
      this.busy = (detail.busy_slots ?? []).filter(
        (s: BusySlot) => s.start_ms < to && s.end_ms > from
      );
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    }
  }

  onDayChange(offset: number): void {
    this.dayOffset = offset;
    this.loadBusy();
    this.errorMsg = '';
  }

  validate(): string {
    const start = TimeUtil.beijingDayHourMs(this.dayOffset, this.startHour);
    const end = TimeUtil.beijingDayHourMs(this.dayOffset, this.endHour);
    if (end <= start) {
      return '结束时间必须晚于开始时间';
    }
    if ((end - start) > 8 * 3600000) {
      return '单次预约不能超过 8 小时';
    }
    if ((start - Date.now()) < 2 * 3600000) {
      return '开始时间需至少提前 2 小时';
    }
    if (this.resource !== null &&
        (this.startHour < this.resource.open_hour || this.endHour > this.resource.close_hour)) {
      return `仅可在 ${this.resource.open_hour}:00–${this.resource.close_hour}:00 预约`;
    }
    for (const slot of this.busy) {
      if (start < slot.end_ms && slot.start_ms < end) {
        return '该时段已被占用，请选择其他时间';
      }
    }
    return '';
  }

  async submit(): Promise<void> {
    const err = this.validate();
    if (err.length > 0) {
      this.errorMsg = err;
      return;
    }
    this.submitting = true;
    try {
      const start = TimeUtil.beijingDayHourMs(this.dayOffset, this.startHour);
      const end = TimeUtil.beijingDayHourMs(this.dayOffset, this.endHour);
      await Api.createReservation(
        this.resourceId, TimeUtil.toIso(start), TimeUtil.toIso(end), this.note, this.allowWaitlist
      );
      promptAction.showToast({ message: this.allowWaitlist ? '已提交候补申请' : '提交成功，等待审批' });
      this.stack.pop();
    } catch (e) {
      this.errorMsg = (e as ApiError).message;
    } finally {
      this.submitting = false;
    }
  }

  dayLabel(offset: number): string {
    if (offset === 0) {
      return '今天';
    }
    if (offset === 1) {
      return '明天';
    }
    return `${offset} 天后`;
  }

  build() {
    Column() {
      if (this.resource === null) {
        LoadingProgress().width(40).height(40).margin({ top: 60 });
      } else {
        Scroll() {
          Column() {
            Text(this.resource.name).fontSize(20).fontWeight(FontWeight.Bold)
              .alignSelf(ItemAlign.Start);
            Text(`${this.resource.location} · 容量 ${this.resource.capacity} 人`)
              .fontSize(13).fontColor('#888888').alignSelf(ItemAlign.Start).margin({ top: 6 });

            Text('选择日期').fontSize(14).fontWeight(FontWeight.Medium)
              .alignSelf(ItemAlign.Start).margin({ top: 24, bottom: 8 });
            Scroll() {
              Row({ space: 8 }) {
                ForEach([0, 1, 2, 3, 4, 5, 6, 7], (d: number) => {
                  Text(this.dayLabel(d)).fontSize(13)
                    .fontColor(this.dayOffset === d ? '#FFFFFF' : '#555555')
                    .backgroundColor(this.dayOffset === d ? '#4054C8' : '#FFFFFF')
                    .padding({ left: 12, right: 12, top: 6, bottom: 6 }).borderRadius(16)
                    .onClick(() => { this.onDayChange(d); });
                });
              };
            }.scrollable(ScrollDirection.Horizontal).width('100%');

            Text('选择时段').fontSize(14).fontWeight(FontWeight.Medium)
              .alignSelf(ItemAlign.Start).margin({ top: 24, bottom: 8 });
            Row() {
              Text('开始时间').fontSize(13).fontColor('#555555');
              Blank();
              Text(`${this.startHour}:00`).fontSize(18).fontWeight(FontWeight.Medium);
            }.width('100%').padding({ top: 10, bottom: 10 });
            Slider({ value: this.startHour, min: this.resource.open_hour, max: 21, step: 1 })
              .width('100%').onChange((v: number) => {
                this.startHour = Math.round(v);
                if (this.endHour <= this.startHour) {
                  this.endHour = this.startHour + 1;
                }
                this.errorMsg = '';
              });

            Row() {
              Text('结束时间').fontSize(13).fontColor('#555555');
              Blank();
              Text(`${this.endHour}:00`).fontSize(18).fontWeight(FontWeight.Medium);
            }.width('100%').padding({ top: 10, bottom: 10 });
            Slider({ value: this.endHour, min: this.startHour + 1, max: this.resource.close_hour, step: 1 })
              .width('100%').onChange((v: number) => {
                this.endHour = Math.round(v);
                this.errorMsg = '';
              });

            if (this.busy.length > 0) {
              Text('当日已占用时段').fontSize(13).fontColor('#888888')
                .alignSelf(ItemAlign.Start).margin({ top: 16, bottom: 6 });
              ForEach(this.busy, (slot: BusySlot) => {
                Text(`${TimeUtil.formatHour(slot.start_ms)} – ${TimeUtil.formatHour(slot.end_ms)}`)
                  .fontSize(12).fontColor('#C0392B').alignSelf(ItemAlign.Start);
              });
            }

            TextInput({ placeholder: '用途说明（选填，最多 200 字）', text: this.note })
              .width('100%').margin({ top: 20 }).onChange((v: string) => { this.note = v; });

            Row() {
              Column() {
                Text('时段冲突时申请候补').fontSize(13).fontColor('#444444');
                Text('占用释放后将按提交顺序自动转正').fontSize(11).fontColor('#999999').margin({ top: 2 });
              }.layoutWeight(1).alignItems(HorizontalAlign.Start);
              Toggle({ type: ToggleType.Switch, isOn: this.allowWaitlist })
                .onChange((on: boolean) => { this.allowWaitlist = on; });
            }.width('100%').margin({ top: 16 });

            if (this.errorMsg.length > 0) {
              Text(this.errorMsg).fontSize(13).fontColor('#C0392B')
                .alignSelf(ItemAlign.Start).margin({ top: 12 });
            }

            Button(this.submitting ? '提交中...' : '提交预约')
              .width('100%').height(46).fontSize(16).margin({ top: 24 })
              .enabled(!this.submitting)
              .onClick(() => { this.submit(); });
          }
          .width('100%').padding(20).alignItems(HorizontalAlign.Start)
          .backgroundColor('#FFFFFF').borderRadius(12)
          .margin({ top: 16, left: 16, right: 16 });
        }.width('100%').layoutWeight(1);
      }
    }
    .width('100%').height('100%').backgroundColor('#F5F6FA');
  }
}
