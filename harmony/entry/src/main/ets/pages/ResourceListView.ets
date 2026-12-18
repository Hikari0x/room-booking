import { promptAction } from '@kit.ArkUI';
import { Api } from '../service/Api';
import { ApiError, Resource, ResourceType } from '../model/Types';
import { typeText } from '../model/Types';

const TYPE_FILTERS: ResourceType[] = ['classroom', 'lab', 'meeting_room', 'equipment'];

@ComponentV2
export struct ResourceListView {
  @Param stack: NavPathStack = new NavPathStack();
  @Local resources: Resource[] = [];
  @Local filter: ResourceType | null = null;
  @Local keyword: string = '';
  @Local loading: boolean = true;

  async aboutToAppear(): Promise<void> {
    await this.load();
  }

  async load(): Promise<void> {
    this.loading = true;
    try {
      this.resources = await Api.listResources(this.filter ?? undefined, this.keyword);
    } catch (e) {
      promptAction.showToast({ message: (e as ApiError).message });
    } finally {
      this.loading = false;
    }
  }

  cardColor(type: ResourceType): string {
    switch (type) {
      case 'classroom': return '#4054C8';
      case 'lab': return '#0B8A72';
      case 'meeting_room': return '#B26A00';
      default: return '#7A4FB3';
    }
  }

  build() {
    Column() {
      Row() {
        Text('可预约资源').fontSize(22).fontWeight(FontWeight.Bold);
        Blank();
        Text(`${this.resources.length} 项`).fontSize(13).fontColor('#888888');
      }
      .width('100%').padding({ left: 20, right: 20, top: 16, bottom: 12 });

      TextInput({ placeholder: '搜索资源名称或位置' })
        .width('calc(100% - 40px)').margin({ left: 20, right: 20, bottom: 12 })
        .onChange((v: string) => { this.keyword = v; this.load(); });

      Scroll() {
        Row({ space: 8 }) {
          ForEach(TYPE_FILTERS, (t: ResourceType) => {
            Text(typeText(t))
              .fontSize(13)
              .fontColor(this.filter === t ? '#FFFFFF' : '#555555')
              .backgroundColor(this.filter === t ? '#4054C8' : '#FFFFFF')
              .padding({ left: 14, right: 14, top: 6, bottom: 6 })
              .borderRadius(16)
              .border({ width: 1, color: this.filter === t ? '#4054C8' : '#E0E0E0' })
              .onClick(() => {
                this.filter = this.filter === t ? null : t;
                this.load();
              });
          });
        }.padding({ left: 20, right: 20, bottom: 12 });
      }.scrollable(ScrollDirection.Horizontal);

      if (this.loading) {
        LoadingProgress().width(40).height(40).margin({ top: 60 });
      } else if (this.resources.length === 0) {
        Column() {
          Text('暂无符合条件的资源').fontSize(14).fontColor('#999999').margin({ top: 60 });
        };
      } else {
        List({ space: 12 }) {
          ForEach(this.resources, (item: Resource) => {
            ListItem() {
              Row() {
                Column() {
                  Text(typeText(item.type))
                    .fontSize(11).fontColor('#FFFFFF')
                    .backgroundColor(this.cardColor(item.type))
                    .padding({ left: 8, right: 8, top: 3, bottom: 3 }).borderRadius(4);
                  Text(item.name).fontSize(16).fontWeight(FontWeight.Medium).margin({ top: 8 });
                  Text(item.location).fontSize(12).fontColor('#888888').margin({ top: 4 });
                  Row() {
                    Text(`容量 ${item.capacity} 人`).fontSize(12).fontColor('#666666');
                    Text(`开放 ${item.open_hour}:00–${item.close_hour}:00`)
                      .fontSize(12).fontColor('#666666').margin({ left: 12 });
                  }.margin({ top: 8 });
                }.layoutWeight(1).alignItems(HorizontalAlign.Start);
                Text('›').fontSize(28).fontColor('#BBBBBB');
              }
              .width('100%').padding(16).backgroundColor('#FFFFFF')
              .borderRadius(12).border({ width: 1, color: '#E8E8E8' });
            }
            .onClick(() => {
              this.stack.pushPath({ name: 'resourceDetail', param: item.id });
            });
          }, (item: Resource) => item.id.toString());
        }
        .width('100%').layoutWeight(1)
        .padding({ left: 20, right: 20 });
      }
    }
    .width('100%').height('100%').backgroundColor('#F5F6FA');
  }
}
