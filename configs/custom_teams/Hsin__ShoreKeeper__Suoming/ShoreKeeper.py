import time

from src.char.BaseChar import BaseChar, SwitchPriority


class ShoreKeeper(BaseChar):
    # [team] 不管协奏满没满, 离场后 16s 内不再回场(内置只在满协奏离场时锁 16s): 防止没攒满时每次心下场都被拉回来
    REVISIT_LOCKOUT = 16.0
    # [team] 变奏入场后跳过战斗检查的最长时间(变奏动画最多等 4s + 解放动画); 内置是整段站场都跳过
    INTRO_SKIP_COMBAT_CHECK = 5.5
    # [team] E 之后普攻+重击补协奏的上限: 一轮普攻约 2.4s + 重击约 1s, 留 0.6s 余量; 云端多给 0.5s
    CON_FILL_TIMEOUT = 4.0
    CON_FILL_CLOUD_EXTRA = 0.5
    # [team] 每次站场最多长按重击 1 次: 上游本意是重击只作补救, 守岸人站场是心的空窗, 提示误识别时也只多按一次
    MAX_HEAVY_PER_STINT = 1
    # [team] 离超时不足 1s 就不再起手重击(heavy_click_forte 自带 2s 等待), 补协奏最坏 = 超时 + 1s
    HEAVY_START_MARGIN = 1.0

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
        # [team] 刚离场 16s 内不接任何切换(另外两人永远可选, 不会出现全员 NO)
        if (self.last_switch_time >= 0
                and self.time_elapsed_accounting_for_freeze(self.last_switch_time) < self.REVISIT_LOCKOUT):
            return SwitchPriority.NO
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def skip_combat_check(self):
        # [team] 站场变长了: 只在变奏入场后的前 5.5s 跳过战斗检查, 之后恢复, 免得敌人死了还在补协奏
        return (self.has_intro
                and time.time() - self.last_switch_in_time < self.INTRO_SKIP_COMBAT_CHECK) or self.flying()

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
        self.click_liberation()
        # [team] 内置的 `if not self.click_resonance()` 恒为假(返回的是元组), 重击从不执行; 改成 E 之后进有上限的补协奏循环(协奏已满则不重击直接走)
        self.click_resonance()
        self.fill_concerto()
        self.switch_next_char()

    def fill_concerto(self):
        # [team] 新增: 普攻攒回路→重击(至多 1 次, 只在协奏还没满时)→普攻, 协奏一满立刻返回, 让延奏(全队增伤 30s)和变奏稳定交给锁暝; 超时就不带延奏离场, 下轮再补
        start = time.time()
        time_out = self.CON_FILL_TIMEOUT + (self.CON_FILL_CLOUD_EXTRA if self.task.is_browser() else 0)
        heavy_count = 0
        while self.time_elapsed_accounting_for_freeze(start) < time_out:
            self.check_combat()
            if self.is_con_full():
                self.logger.info(f'ShoreKeeper concerto full after {time.time() - start:.2f}s')
                return True
            if (heavy_count < self.MAX_HEAVY_PER_STINT
                    and self.time_elapsed_accounting_for_freeze(start) < time_out - self.HEAVY_START_MARGIN
                    and self.is_mouse_forte_full()):
                heavy_count += 1
                self.heavy_click_forte(self.is_mouse_forte_full)
            else:
                self.click(interval=0.1)
            self.task.next_frame()
        self.logger.info(f'ShoreKeeper concerto not full in {time_out}s, leave without outro')
        return False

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
