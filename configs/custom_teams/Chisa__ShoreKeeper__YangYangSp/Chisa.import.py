import time

# [team] 固定轮转需要 SwitchPriority, 并用 Labels 里的 char_name 识别队友
from src.Labels import Labels
from src.char.BaseChar import BaseChar, CharType, SwitchPriority, get_default_buff_time


class Chisa(BaseChar):
    SUPPORT_ACTION_DURATION = 1.2
    SUPPORT_LONG_ACTION_DURATION = 10.0
    INTRO_NORMAL_ATTACK_DURATION = 2.0
    # [team] 电锯打完协奏还没满时, 最多再补这么久的E/普攻, 让玄翎吃到变奏和延奏(虚湮之线)
    TEAM_CON_TAIL_DURATION = 2.5
    # [team] 每次上场最多尝试放R的次数, 防止R图标误判为可用时整段时间都卡在放R上
    TEAM_LIBERATION_MAX_TRIES = 2

    def is_dps_config(self):
        return self.task and self.task.char_config.get("Chisa DPS")

    def get_char_type(self):
        if self.is_dps_config():
            return CharType.MAIN_DPS
        return super().get_char_type()

    def get_buff_time(self):
        if self.is_dps_config():
            return get_default_buff_time(CharType.MAIN_DPS)
        return super().get_buff_time()

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # [team] 固定轮转 守岸人→千咲→玄翎: 守岸人下场优先交给千咲; 用HIGH而不是MUST, 不触发need_fast_perform
        current_name = current_char.char_name if current_char else None
        if current_name == Labels.char_shorekeeper:
            return SwitchPriority.HIGH
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def healer_full_con_switch_locked(self):
        # [team] 千咲在本队是增益位, 不套用治疗位满协奏下场后16秒的回切锁, 否则守岸人会按计时跳过千咲直接切玄翎
        return False

    def team_con_full(self):
        # [team] 离场不可撤销: 云端压缩画面下要求连续两帧协奏满才算满, PC保持内置的单帧判定
        if not self.is_con_full():
            return False
        if not self.task.is_browser():
            return True
        self.task.next_frame()
        return self.is_con_full()

    def do_perform(self):
        if self.is_dps_config():
            return self.do_dps_perform()
        return self.do_support_perform()

    def do_support_perform(self):
        # [team] 固定轮转下千咲每轮都要自己打满协奏把变奏交给玄翎, 不再按20秒增益计时走1.2秒短轴(循环约20秒, 长短轴会随机交替)
        needs_long_actions = True
        if self.has_intro:
            self.continues_normal_attack(self.INTRO_NORMAL_ATTACK_DURATION)

        duration = (self.SUPPORT_LONG_ACTION_DURATION
                    if needs_long_actions else self.SUPPORT_ACTION_DURATION)
        if self.flying() and not self.liberation_available() and not self.resonance_available():
            self.wait_down()
        self.click_echo(time_out=0)

        start = time.time()
        lib_tries = 0  # [team] 本次上场已尝试放R的次数
        forte_done = False  # [team] 本次上场电锯是否已经打完, 打完后不再开第二次
        while self.time_elapsed_accounting_for_freeze(start) < duration:
            self.cycle_start()
            # [team] R(虚湮上限)排在满协奏离场之前: 协奏已满但R亮着时先放R再走; 限次数, 放不出来就继续后面的动作
            if lib_tries < self.TEAM_LIBERATION_MAX_TRIES and self.liberation_available():
                lib_tries += 1
                self.click_liberation(wait_if_cd_ready=0)
            elif self.team_con_full():
                return self.switch_next_char()
            elif not forte_done and self.is_forte_full():
                if self.perform_forte():
                    # [team] 电锯后不立刻下场: 协奏未满就限时补E/普攻到满(循环顶部满了就走), 总时长仍不超过原上限
                    forte_done = True
                    duration = min(duration, self.time_elapsed_accounting_for_freeze(start)
                                   + self.TEAM_CON_TAIL_DURATION)
            elif self.click_resonance(time_out=0)[0]:
                pass
            else:
                self.click()
            self.cycle_sleep()

        return self.switch_next_char()

    def do_dps_perform(self):
        timeout = 2.5
        self.check_f_on_switch = True
        if self.has_intro:
            self.continues_normal_attack(0.8)
            timeout = 2.3
        if self.flying() and not self.liberation_available() and not self.resonance_available():
            self.wait_down()
        self.click_echo()
        start = time.time()
        under_liber = False
        while time.time() - start < timeout:
            if time.time() - start < 0.5 and self.click_liberation():
                start = time.time()
                under_liber = True
                timeout = 10
                self.sleep(0.2)
            if time.time() - start < 0.5 and not self.is_forte_full() and self.click_resonance()[0]:
                start = time.time()
                if timeout != 10:
                    timeout = 1.7
            if (under_liber or self.is_dps_config()) and self.is_forte_full() and self.perform_forte():
                self.check_f_on_switch = False
                return self.switch_next_char()
            self.click()
            self.check_combat()
            self.task.next_frame()
        self.switch_next_char()

    def perform_forte(self):
        if self.flying():
            self.wait_down()
        self.task.send_key(self.get_resonance_key(), down_time=1.2)
        # [team] 云端画面有延迟: 长按E后给回路图标最多0.4秒刷新再判断是否进了电锯形态, PC保持内置的单帧判定
        if self.task.is_browser():
            if not self.task.wait_until(lambda: not self.is_forte_full(), time_out=0.4, settle_time=0):
                return False
        elif self.is_forte_full():
            return False
        # [team] 等同 heavy_attack(3.5), 但用 finally 保证战斗中途结束抛异常时也松开鼠标, 避免云端浏览器残留按下状态
        self.check_combat()
        self.task.mouse_down()
        try:
            self.sleep(3.5)
        finally:
            self.task.mouse_up()
        self.sleep(0.01)
        return True
