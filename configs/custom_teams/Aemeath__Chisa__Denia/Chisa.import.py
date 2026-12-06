import time

# [team] 额外导入 SwitchPriority, 供 get_switch_priority 钉死"爱弥斯离场先回千咲"
from src.char.BaseChar import BaseChar, CharType, SwitchPriority, get_default_buff_time


class Chisa(BaseChar):
    SUPPORT_ACTION_DURATION = 1.2
    SUPPORT_LONG_ACTION_DURATION = 10.0
    INTRO_NORMAL_ATTACK_DURATION = 2.0
    # [team] 满协奏离场后的通用切入锁定由 16s 缩到 10s: 爱弥斯爆发结束时(距千咲离场最快约 15s)千咲必须已解锁,
    # [team] 否则爱弥斯的延奏会被送给达妮娅、顺序翻转; 本队"还没轮到千咲"由下面的 support_due() 判断, 不再依赖这个锁
    HEALER_FULL_CON_SWITCH_LOCKOUT = 10.0
    # [team] 电锯打完协奏仍未满时最多再补普攻的时长(秒): 满协奏离场才有延奏(虚湮之线给下一个登场的爱弥斯)
    POST_FORTE_CON_WAIT = 2.0
    # [team] 云端(浏览器)长按 E 后回路状态单帧误读的复核时长(秒), 仅 is_browser() 生效
    CLOUD_FORTE_RECHECK_TIME = 0.4
    # [team] 每次上场最多尝试放 R 的次数, 防止图标亮着却放不出时整段时间都耗在按 R 上
    SUPPORT_LIBERATION_ATTEMPTS = 2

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

    def support_due(self):
        # [team] 是否轮到千咲铺垫: 从未给过延奏/增益已过期, 或者达妮娅在千咲上次延奏之后又给过延奏(说明上一轮已经走完)。
        # [team] 只用 BaseChar 自带的 last_buff_time, 不依赖其他自定义文件的私有属性, 也不靠时间阈值猜
        if not self.has_buff():
            return True
        for char in getattr(self.task, 'chars', []):
            if char and char is not self and char.char_name == 'char_denia':
                return char.last_buff_time > self.last_buff_time
        return False

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # [team] 固定轴 千咲→(爱弥斯空过)→达妮娅→爱弥斯爆发→千咲。爱弥斯离场时: 轮到千咲 → HIGH(爆发结束必回千咲, 不让通用选人器
        # [team] 在千咲 20s 标记还剩一点时把延奏送给达妮娅); 还没轮到 → NO(千咲刚给完延奏, 该达妮娅了; 达妮娅没带满协奏离场时也回达妮娅补协奏,
        # [team] 而不是让千咲重打一整套)。达妮娅的优先级最低也是 NO+1, 所以不会出现全员不可切。DPS 模式不干预。
        # [team] 副作用: 没轮到千咲时, 战斗前后"切到治疗"(switch_healer 用 has_intro=False 询问)在爱弥斯站场期间也会被这个 NO 挡掉
        if not self.is_dps_config() and current_char is not None and current_char.char_name == 'char_aemeath':
            return SwitchPriority.HIGH if self.support_due() else SwitchPriority.NO
        # [team] 达妮娅带延奏离场: 延奏只能给爱弥斯(这是全队的主爆发窗口)。内置下千咲 20s 标记一过期, 通用选人器会先挑
        # [team] "没增益的辅助", 把达妮娅的延奏送给千咲(云端 千咲离场→达妮娅离场 可达 20s 左右)。这里降到 NO+1, 爱弥斯(NORMAL)
        # [team] 必定胜出且不会全员不可切; 千咲标记已过期时爱弥斯照样凭达妮娅的延奏爆发(见 Aemeath.denia_intro_ready), 之后再回千咲
        if (not self.is_dps_config() and has_intro and current_char is not None
                and current_char.char_name == 'char_denia'):
            return SwitchPriority.NO + 1
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def do_perform(self):
        if self.is_dps_config():
            return self.do_dps_perform()
        return self.do_support_perform()

    def do_support_perform(self):
        # [team] 内置: self.has_intro and not self.has_buff()。固定轴里千咲每轮都是第一个铺垫位: 只要轮到她就打完整流程
        # [team] (R→电锯→满协奏), 不再要求变奏入场; 否则爱弥斯没满协奏/云端协奏漏读时千咲只打 1.2s 就走, 整轮的延奏都落空
        needs_long_actions = self.support_due()
        if self.has_intro:
            self.continues_normal_attack(self.INTRO_NORMAL_ATTACK_DURATION)

        duration = (self.SUPPORT_LONG_ACTION_DURATION
                    if needs_long_actions else self.SUPPORT_ACTION_DURATION)
        if self.flying() and not self.liberation_available() and not self.resonance_available():
            self.wait_down()
        self.click_echo(time_out=0)

        # [team] 本次上场已尝试放 R 的次数
        liberation_attempts = 0
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < duration:
            self.cycle_start()
            # [team] R(虚湮上限)亮着就先放再谈离场: 内置满协奏时直接走, 带着满协奏入场的那一轮 R 就漏了
            liberation_ready = (liberation_attempts < self.SUPPORT_LIBERATION_ATTEMPTS
                                and self.liberation_available())
            if self.is_con_full() and not liberation_ready:
                return self.switch_next_char()
            if liberation_ready:
                liberation_attempts += 1
                self.click_liberation(wait_if_cd_ready=0)
            elif self.is_forte_full():
                if self.perform_forte():
                    # [team] 电锯期间 R 才亮起(或云端入场那几帧漏读)时, 离场前补放一次, 保证爱弥斯爆发前虚湮已挂上
                    if (liberation_attempts < self.SUPPORT_LIBERATION_ATTEMPTS
                            and self.liberation_available()):
                        liberation_attempts += 1
                        self.click_liberation(wait_if_cd_ready=0)
                    # [team] 电锯后协奏未满则补普攻到满(有上限), 满了立刻离场把延奏交给爱弥斯
                    if needs_long_actions:
                        self.continues_normal_attack(self.POST_FORTE_CON_WAIT, until_con_full=True)
                    break
            elif self.click_resonance(time_out=0)[0]:
                pass
            else:
                self.click()
            self.cycle_sleep()

        # [team] 与内置一样不传 free_intro: 只有协奏读满(=1)才算给出延奏。按"接近满"记账会把没发生的延奏记成增益+切入锁定,
        # [team] support_due() 随后 20s 内都认为千咲已铺垫, 漏掉的延奏在爆发前不会重试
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
        if self.is_forte_full():
            # [team] 云端画面有延迟/重复帧: 回路仍显示为满时短暂复核, 确认确实没进电锯形态才放弃; PC 与内置一致直接返回
            if not (self.task.is_browser() and self.task.wait_until(
                    lambda: not self.is_forte_full(), time_out=self.CLOUD_FORTE_RECHECK_TIME)):
                return False
        # [team] 内置 self.heavy_attack(3.5): 长按期间战斗结束(sleep 抛出脱战异常)时不会松开鼠标, 左键会一直按着;
        # [team] 动作与时长不变, 只是用 try/finally 保证松键
        self.check_combat()
        self.task.mouse_down()
        try:
            self.sleep(3.5)
        finally:
            self.task.mouse_up()
        self.sleep(0.01)
        return True
