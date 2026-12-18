import { promptAction } from '@kit.ArkUI';
import { session } from '../model/Session';
import { ResourceListView } from './ResourceListView';
import { ReservationListView } from './ReservationListView';
import { ApprovalView } from './ApprovalView';
import { NotificationView } from './NotificationView';
import { StatsView } from './StatsView';
import { LoginView } from './LoginPage';
import { ReservationDetailPage } from './ReservationDetailPage';
import { CreateReservationPage } from './CreateReservationPage';

@Entry
@Component
struct Index {
  @State loggedIn: boolean = false;
  @State navPathStack: NavPathStack = new NavPathStack();
  @State currentTab: number = 0;

  aboutToAppear(): void {
    this.loggedIn = session.isLoggedIn();
  }

  @Builder
  pageMap(name: string, param: Object) {
    if (name === 'resourceDetail') {
      CreateReservationPage({ stack: this.navPathStack, resourceId: Number(param) });
    } else if (name === 'reservationDetail') {
      ReservationDetailPage({ stack: this.navPathStack, reservationId: Number(param) });
    }
  }

  onTabChange(index: number): void {
    if ((index === 3 || index === 4) && !session.isAdmin()) {
      promptAction.showToast({ message: '仅管理员可访问该模块' });
      return;
    }
    this.currentTab = index;
  }

  build() {
    if (!this.loggedIn) {
      LoginView({ onSuccess: () => { this.loggedIn = true; } })
    } else {
      Navigation(this.navPathStack) {
        Column() {
          Row() {
            Text('校园资源预约').fontSize(16).fontWeight(FontWeight.Bold)
              .fontColor('#FFFFFF');
            Blank();
            Text(session.user?.name ?? '').fontSize(13).fontColor('#E0E7FF');
            Text('退出').fontSize(13).fontColor('#FFFFFF')
              .margin({ left: 12 })
              .onClick(() => {
                session.reset();
                this.loggedIn = false;
                this.currentTab = 0;
              });
          }
          .width('100%').height(52).padding({ left: 20, right: 20 })
          .backgroundColor('#4054C8');

          Tabs({ index: this.currentTab, barPosition: BarPosition.End }) {
            TabContent() {
              ResourceListView({ stack: this.navPathStack });
            }.tabBar(this.tabBuilder(0, '资源'));

            TabContent() {
              ReservationListView({ stack: this.navPathStack });
            }.tabBar(this.tabBuilder(1, '预约'));

            TabContent() {
              NotificationView();
            }.tabBar(this.tabBuilder(2, '消息'));

            if (session.isAdmin()) {
              TabContent() {
                ApprovalView();
              }.tabBar(this.tabBuilder(3, '审批'));

              TabContent() {
                StatsView();
              }.tabBar(this.tabBuilder(4, '看板'));
            }
          }
          .onChange((index: number) => { this.onTabChange(index); })
          .width('100%').height('100%');
        }
        .width('100%').height('100%');
      }
      .navDestination(this.pageMap)
      .mode(NavigationMode.Stack)
      .hideTitleBar(true)
      .width('100%').height('100%');
    }
  }

  @Builder
  tabBuilder(index: number, label: string): void {
    Text(label)
      .fontSize(15)
      .fontWeight(this.currentTab === index ? FontWeight.Bold : FontWeight.Normal)
      .fontColor(this.currentTab === index ? '#4054C8' : '#999999');
  }
}
