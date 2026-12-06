import time
from src.char.BaseChar import BaseChar, SwitchPriority


class Mornye(BaseChar):
    # [team] 云端: 空中状态(has_long_action2)单帧读不到时, 边普攻边复核的最长时间 (秒)
    CLOUD_ON_AIR_CONFIRM = 0.3
    # [team] 云端: 长按重击期间回路图标单帧读不到时的复核时间 (秒), 复核期间不点击
    CLOUD_FORTE_CONFIRM = 0.15
    # [team] 云端: 声骸图标从第一次读到变暗起满这么久、且期间没再读到亮, 才判定为被击飞 (秒)
    CLOUD_ELBOW_CONFIRM = 0.25

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_heavy = 0
        self.echo_lit_on_air = False
        # [team] 云端击飞判定去抖用: 声骸图标开始变暗的时间, 0 表示当前是亮的/未计时
        self.echo_dark_since = 0

    def do_perform(self):
        if self.has_intro:
            self.continues_normal_attack(1.33)
        self.check_f_on_switch = True
        if not self.on_air():
            if self.combo_limit():
                self.logger.debug("perform quick actions")
                if self.click_echo():
                    return self.switch_next_char()
                elif self.click_resonance()[0]:
                    """地面奶一下，防止主C死亡"""
                    return self.switch_next_char()
                else:
                    self.continues_normal_attack(0.1)
                    return self.switch_next_char()
            self.not_on_air_actions()

        # [team] 云端: 这里单帧没读到空中状态就会不做空中重击直接切人, 改用带复核的 still_on_air (PC 仍为单帧)
        if self.still_on_air():
            self.on_air_actions()
        self.switch_next_char()

    def on_air(self):
        return self.has_long_action2()

    def on_air_actions(self):
        self.echo_lit_on_air = False
        # [team] 每次进入空中阶段同时清掉去抖计时
        self.echo_dark_since = 0
        self.logger.debug("on_air start attacking")
        start = time.time()
        # [team] 云端: has_long_action2 单帧漏检不再直接当作落地而放弃重击, 改用带复核的 still_on_air (PC 仍为单帧)
        while (
                time.time() - start < 10
                and self.still_on_air()
        ):
            if self.detect_elbow_strike():
                self.logger.debug("Detected an elbow strike, attempting to reset.")
                self.task.wait_until(lambda: not self.detect_elbow_strike(),
                                     post_action=lambda: self.continues_right_click(0.05), time_out=1.5)
            self.click_liberation()
            if self.on_air() and self.is_mouse_forte_full():
                self.logger.debug("mouse forte full, heavy attack")
                # [team] 云端: 回路图标单帧漏检会提前松开重击却照样记 last_heavy (之后 23 秒只做快速动作), 改用带复核的 heavy_hold_condition
                if self.heavy_click_forte(
                        check_fun=self.heavy_hold_condition):
                    if self.detect_elbow_strike():
                        continue
                    # 协奏未满则先普攻补满（最多 2s），仍不满再放声骸
                    if not self.task.wait_until(lambda: self.is_con_full(), time_out=1.5):
                        fill_start = time.time()
                        while not self.is_con_full() and time.time() - fill_start < 2 and self.on_air():
                            self.continues_normal_attack(0.5)
                            if self.detect_elbow_strike():
                                break
                        if not self.is_con_full():
                            self.click_echo(duration=0.2)
                    self.last_heavy = time.time()
                    self.check_f_on_switch = False
                    break
            self.click_resonance()
            self.click()
            self.sleep(0.01)
        self.logger.debug("finished attacking on_air")

    def not_on_air_actions(self):
        self.logger.debug("not on_air start attacking")
        start = time.time()
        try_douge = True
        while time.time() - start < 10 and not self.on_air():
            self.click()
            self.click_resonance()
            self.check_combat()
            self.sleep(0.1)
            if self.is_mouse_forte_full():
                if try_douge:
                    self.task.click(key="right")
                    try_douge = False
                self.heavy_attack()
                self.sleep(0.3)

    def on_combat_end(self, chars):
        self.switch_other_char()

    def combo_limit(self):
        return self.time_elapsed_accounting_for_freeze(self.last_heavy) < 23

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        if has_intro and current_char and current_char.char_name in {'char_aemeath', 'char_qingxiao'}:
            return SwitchPriority.MUST
        from src.char.Linnai import Linnai
        if has_intro and current_char and self.task.has_char(Linnai) and current_char.char_name != 'char_linnai':
            return SwitchPriority.MUST
        # [team] 固定 绯雪→莫宁→琳奈→绯雪: 绯雪没满协奏离场 (大招在 CD 的速切, 或云端漏读协奏) 时也先回莫宁, 不交给通用选人逻辑;
        # [team] 本文件只在 绯雪/琳奈/莫宁 三人齐全时加载, 所以不用再判断琳奈在不在队 (满协奏离场走上面的内置规则)
        if current_char and current_char.char_name == 'char_hiyuki':
            return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def still_on_air(self):
        # [team] 新增: PC 上等同内置的 on_air() 单帧判断; 云端读不到时边普攻边复核 CLOUD_ON_AIR_CONFIRM 秒, 期间再读到就仍算在空中
        if self.on_air():
            return True
        if not self.task.is_browser():
            return False
        return bool(self.task.wait_until(self.on_air, post_action=self.click, time_out=self.CLOUD_ON_AIR_CONFIRM))

    def heavy_hold_condition(self):
        # [team] 新增: 重击长按的保持条件, PC 上等同内置 lambda (回路仍满且没被击飞);
        # [team] 云端回路图标读不到时再取帧复核 CLOUD_FORTE_CONFIRM 秒 (不点击, 不打断长按)
        full = self.is_mouse_forte_full()
        if not full and self.task.is_browser():
            full = self.task.wait_until(self.is_mouse_forte_full, time_out=self.CLOUD_FORTE_CONFIRM)
        return bool(full) and not self.detect_elbow_strike()

    def detect_elbow_strike(self):
        # 声骸图标在空中亮过再变暗才算被击飞，起飞过渡中或空中不能放的声骸图标本来就是暗的
        if self.available('echo', check_color=True):
            self.echo_lit_on_air = True
            # [team] 图标亮着, 清掉去抖计时
            self.echo_dark_since = 0
            return False
        # [team] 云端: 压缩/丢帧或 CD 的 OCR 误读会让声骸图标单帧"变暗", 直接判击飞会误闪避并打断重击; 改为从第一次读到变暗起满 CLOUD_ELBOW_CONFIRM 秒、
        # [team] 且期间没有任何一次读到亮才算 (PC 仍为内置逻辑)。按"首次变暗"计时而不是要求连续采样: 空中循环两次检查之间隔着大招/E 的点按 (0.2~2 秒), 要求连续会让真击飞永远确认不了
        if self.echo_lit_on_air and self.task.is_browser():
            now = time.time()
            if not self.echo_dark_since:
                self.echo_dark_since = now
            return now - self.echo_dark_since >= self.CLOUD_ELBOW_CONFIRM
        return self.echo_lit_on_air
