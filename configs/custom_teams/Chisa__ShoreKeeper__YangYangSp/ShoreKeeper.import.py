import time

from src.char.BaseChar import BaseChar, SwitchPriority
# [team] 用 Labels 里的 char_name 识别队友来固定轮转
from src.Labels import Labels
# [team] BaseCombatTask.switch_next_char 靠 isinstance(内置ShoreKeeper) 在变奏入场动画时跳过战斗检查, 所以继承内置类保住这个豁免
from src.char.ShoreKeeper import ShoreKeeper as BuiltinShoreKeeper


class ShoreKeeper(BuiltinShoreKeeper):  # [team] 基类由 BaseChar 换成内置 ShoreKeeper, 其余是内置代码的完整副本
    # [team] 放过R或E后最多留场这么久补协奏(普攻+一次蓄力重击), 满了立刻走
    TEAM_CON_BUILD_TIME_OUT = 3.5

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
        # [team] 千咲下场只能交给玄翎: 否则守岸人没有增益标记时, 通用选人会把千咲的变奏/延奏(虚湮之线)分给守岸人
        if current_name in (Labels.char_chisa, Labels.char_chisa2):
            return SwitchPriority.NO
        # [team] 固定轮转 守岸人→千咲→玄翎: 玄翎下场固定回守岸人; 用HIGH而不是MUST, 不触发need_fast_perform
        if current_name == Labels.yangyang_sp:
            return SwitchPriority.HIGH
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def healer_full_con_switch_locked(self):
        # [team] 固定轮转一圈约16~25秒, 正好卡在治疗位16秒回切锁的边界上, 保留它会让顺序随计时抖动, 所以本队关闭
        return False

    def team_con_full(self):
        # [team] 离场不可撤销: 云端压缩画面下要求连续两帧协奏满才算满, PC保持单帧判定
        if not self.is_con_full():
            return False
        if not self.task.is_browser():
            return True
        self.task.next_frame()
        return self.is_con_full()

    def team_build_concerto(self):
        # [team] 限时补协奏: 守岸人满协奏下场千咲才有变奏(星域升级)和延奏全队增伤; 超时没满就带着协奏走, 下轮更快
        start = time.time()
        heavy_used = False
        liberation_tried = False
        while self.time_elapsed_accounting_for_freeze(start) < self.TEAM_CON_BUILD_TIME_OUT:
            self.check_combat()
            if self.team_con_full():
                return True
            if not liberation_tried and self.liberation_available():
                liberation_tried = True
                self.click_liberation()
            elif not heavy_used and self.is_mouse_forte_full():
                heavy_used = True
                self.heavy_click_forte(self.is_mouse_forte_full)
            else:
                self.task.click()
            self.sleep(0.1)
        return False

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
        self.click_echo(time_out=0)
        # [team] 记下R/E是否真的放出(内置 `if not self.click_resonance()` 拿到的是元组恒为真, 重击分支从不执行, 重击改到补协奏里做)
        liberation_used = self.click_liberation()
        resonance_used = self.click_resonance()[0]
        # [team] 只有放出过R或E才留场补协奏; 两个都在冷却说明回来得太早, 3.5秒也补不满, 直接走把时间让给千咲和玄翎
        if liberation_used or resonance_used:
            self.team_build_concerto()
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
