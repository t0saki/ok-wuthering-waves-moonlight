import time

from src.char.BaseChar import BaseChar, SwitchPriority
# [team] 继承内置守岸人(类体仍是内置代码的完整拷贝, 方便对比): BaseCombatTask.switch_next_char 用
# [team] isinstance(switch_to, ShoreKeeper) 在她带变奏入场的演出期间跳过脱战检测, 独立拷贝的类会让这层保护失效
from src.char.ShoreKeeper import ShoreKeeper as BuiltinShoreKeeper


class ShoreKeeper(BuiltinShoreKeeper):
    # [team] 本轮站场上限(秒, 扣除解放动画冻结): 协奏满就走, 读不到满也最多打这么久; 云端读帧/按键有延迟多给 1 秒
    TEAM_FIELD_TIME_OUT = 8.0
    TEAM_FIELD_TIME_OUT_CLOUD_EXTRA = 1.0
    # [team] 普攻攒回路的等待上限(秒): 按"一套普攻约 4 段大致能攒满"估的(未实测), 攒不满也只是到时间进下一步
    TEAM_BASIC_STRING_TIME_OUT = 3.2
    # [team] 关闭通用的治疗 16 秒回切锁定: 本队顺序已由优先级钉死(只有爱弥斯会切回守岸人),
    # [team] 锁定只会在爱弥斯爆发较快时把她的延奏错给达妮娅, 多绕一圈空爆发
    HEALER_FULL_CON_SWITCH_LOCKOUT = 0.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.outrotime = -1
        self.dodge_count = 0
        self.attribute = 0
        self.check_f_on_switch = True

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        self.decide_teammate()
        current_name = current_char.char_name if current_char else None
        if self.attribute == 2 and has_intro and current_name in {'Augusta', 'char_augusta'}:
            return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def skip_combat_check(self):
        return self.has_intro or self.flying()

    def decide_teammate(self):
        from src.char.Augusta import Augusta
        if self.attribute > 0:
            return
        if self.task.has_char(Augusta):
            self.attribute = 2
        else:
            self.attribute = 1

    def team_forte_or_con_full(self):
        # [team] 普攻阶段的结束条件: 回路满(找图)或协奏已满
        return self.is_mouse_forte_full() or self.is_con_full()

    def team_rotation(self):
        # [team] 固定轴里守岸人必须协奏满离场: 她的增益标记(28秒)和给达妮娅的变奏都靠这个, 原版 E 完就走几乎攒不满
        limit = self.TEAM_FIELD_TIME_OUT
        if self.task.is_browser():
            limit += self.TEAM_FIELD_TIME_OUT_CLOUD_EXTRA
        start = time.time()
        # [team] 1) 普攻到回路满, 最多一套 AAAA 的时间
        self.continues_click_until(self.team_forte_or_con_full, self.TEAM_BASIC_STRING_TIME_OUT)
        # [team] 2) 回路满就重击(heavy_click_forte 自带 2 秒上限; 原版 `if not self.click_resonance()` 恒为假, 重击从未触发)
        self.heavy_click_forte(self.is_mouse_forte_full)
        # [team] 3) 解放挪到离场前: 星域 30 秒从此刻算起, 才盖得住 达妮娅一轮 + 爱弥斯整段爆发(含二段解放)
        self.click_liberation()
        # [team] 4) 协奏还没满就继续 普攻/重击/E, 直到满或超时
        while self.time_elapsed_accounting_for_freeze(start) < limit:
            if self.is_con_full():
                break
            # [team] 第 3 步时解放还在 CD 的话, 转好就补放; 放不出来(如大世界关闭了解放)就照常走下面的分支, 不空转
            if self.liberation_available() and self.click_liberation():
                pass
            elif self.is_mouse_forte_full():
                self.heavy_click_forte(self.is_mouse_forte_full)
            elif not self.click_resonance()[0]:
                self.click()
            self.sleep(0.1)

    def do_perform(self):
        if self.has_intro:
            self.task.skip_combat_check = True
            try:
                self.logger.debug('ShoreKeeper wait intro animation')
                time.sleep(0.1)
                if not self.task.in_team_and_world():
                    self.task.wait_in_team_and_world(time_out=4, raise_if_not_found=False)
                else:
                    self.continues_normal_attack(1.2)
            finally:
                self.task.skip_combat_check = False
            # [team] 入场演出已处理完, 清掉 has_intro: 否则 skip_combat_check() 会让加长后的整段站场都不做脱战检测
            self.has_intro = False
        self.click_echo(time_out=0)
        # [team] 原版: 解放 → E → 立刻切人。本队: E → 普攻攒回路 → 重击 → 解放 → 补满协奏(见 team_rotation)
        self.click_resonance()
        self.team_rotation()
        self.switch_next_char()

    def switch_next_char(self, *args, **kwargs):
        if self.is_con_full():
            self.outrotime = time.time()
            self.dodge_count = 5
        return super().switch_next_char(*args, **kwargs)

    def auto_dodge(self, condition):
        clicked = False
        if self.time_elapsed_accounting_for_freeze(self.outrotime) < 30 and self.dodge_count > 0:
            start = time.time()
            while time.time() - start < 1.5:
                if not condition():
                    break
                self.continues_right_click(0.05)
                self.sleep(0.05)
                clicked = True
                self.task.next_frame()
        if clicked:
            self.dodge_count -= 1
            self.logger.info('ShoreKeepers auto dodge success!')
        return clicked
