import time

from src.Labels import Labels
from src.char.BaseChar import BaseChar, SwitchPriority


class Suisui(BaseChar):
    ATTACK_INTERVAL = 0.1
    FORTE_TIMEOUT = 26.0
    CONCERTO_TIMEOUT = 12.0
    FORTE3_SWITCH_LOCKOUT = 16.0
    MAIN_DPS_FORTE3_SWITCH_LOCKOUT = 32
    # [team] 回路2/回路3模板阈值: PC 沿用原版 0.75
    FORTE_THRESHOLD = 0.75
    # [team] 云端视频压缩后小图标匹配分偏低, 阈值略放宽; 误判风险由"切人前连续两次确认"兜住
    CLOUD_FORTE_THRESHOLD = 0.70
    # [team] 云端兜底: 协奏已满这么多秒还识别不到回路3, 视为识别失败, 放大招后直接切人(原版要等满 26s/12s 超时)
    CLOUD_CON_FULL_WAIT = 5.0
    # [team] 无变奏留场(见下方 quick_e_done)时攒回路3的时间上限; 有变奏上场仍用原版 FORTE_TIMEOUT 26s。
    # [team] 留场是本队特意对PC也生效的改动, 缩短上限是为了回路3识别失败时不会无变奏占场 26s+12s
    TEAM_STAY_FORTE_TIMEOUT = 12.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_forte3_switch = -1
        self.should_heavy = False
        # [team] 本场战斗是否已不再允许"无变奏上场放完E就切走"(用过一次, 或已经打完过一轮满协奏离场)
        self.quick_e_done = False
        # [team] 云端兜底用: 本次上场第一次读到协奏满的时间
        self.con_full_since = -1

    def reset_state(self):
        super().reset_state()
        self.last_forte3_switch = -1
        self.should_heavy = False
        # [team] 每场战斗开始时重置
        self.quick_e_done = False

    def do_perform(self):
        if not self.should_heavy:
            self.should_heavy = self.has_intro
        self.perform_forte3_rotation()
        self.switch_next_char()

    def perform_forte3_rotation(self):
        start = time.time()
        # [team] 每次上场重置云端兜底计时
        self.con_full_since = -1
        # [team] 留场模式下本次上场是否已经补过一次E, 防止E图标不变时每圈都卡在按E上
        stay_e_tried = False
        # [team] 是否由云端兜底(协奏满太久仍无回路3)跳出攒回路循环
        cloud_fallback = False
        # [team] 无变奏留场上场用较短的攒回路上限, 其余情况(有变奏、开场快速E)保持原版26s
        forte_timeout = (self.TEAM_STAY_FORTE_TIMEOUT if self.quick_e_done and not self.has_intro
                         else self.FORTE_TIMEOUT)
        if self.should_heavy:
            if self.has_intro:
                self.heavy_attack(1.5)
            self.click_resonance()
            self.should_heavy = False
        while self.time_elapsed_accounting_for_freeze(start) < forte_timeout:
            if self.forte3_available():
                self.logger.debug('forte3 available')
                break
            elif self.forte2_available() or self.forte3_available():
                self.logger.debug('forte2 available')
                for i in range(7):
                    if self.forte3_available():
                        break
                    self.click(after_sleep=0.1)
                break
            # [team] 云端兜底: 协奏满了很久仍没识别到回路2/3, 不再等到26s超时, 直接去放大招并切人
            if self.cloud_con_full_too_long():
                self.logger.warning('Suisui cloud fallback: concerto full but forte3 not detected')
                cloud_fallback = True
                break
            self.cycle_start()
            if not self.has_intro:
                # [team] 原版每次无变奏上场只要E亮着就"放E立刻切走"。本队穗穗只从千咲手里接场, 千咲没攒满协奏时
                # [team] 她会一直无变奏上场、反复放E就走, 永远打不出回路3和延奏。改为每场战斗只在开场保留一次(原版快速启动),
                # [team] 之后无变奏上场照样放E但留场攒回路3→大招→满协奏, 保证玄翎拿到延奏
                if self.quick_e_done:
                    if not stay_e_tried:
                        stay_e_tried = bool(self.try_e())
                elif self.try_e():
                    self.quick_e_done = True
                    # do_perform switches once after this returns; switching here too
                    # sent a second switch from a character no longer on field.
                    return
            self.click()
            self.cycle_sleep(self.ATTACK_INTERVAL)
        else:
            self.logger.warning('Suisui forte3 detection timed out')
            # [team] 云端兜底: 普攻到超时还没识别到回路3, 多半是识别失败而不是没攒够, 仍放一次大招(治疗+增益)再切人; PC保持原版直接切人
            if self.task.is_browser():
                self.click_liberation(wait_if_cd_ready=0)
            return

        liberation_clicked = False
        # [team] 云端用: 上一次循环是否已经满足"协奏满+回路3"
        exit_ready = False
        # [team] 正常识别到回路2/3进入本循环时, 云端兜底计时重新开始: 协奏早就满了的话, 旧计时会让大招后第一次
        # [team] 没读到回路3就立刻切人。兜底跳出的情况不重置, 仍是放完大招直接走
        if not cloud_fallback:
            self.con_full_since = -1
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < self.CONCERTO_TIMEOUT:
            if not liberation_clicked:
                liberation_clicked = self.click_liberation(wait_if_cd_ready=0)
                if liberation_clicked:
                    self.task.next_frame()
                    continue
            if self.is_con_full() and self.forte3_available():
                # [team] 延奏切人不可撤回: 云端要求连续两次循环(间隔0.1s)都满足才切, PC保持原版单次判断
                if exit_ready or not self.task.is_browser():
                    return
                exit_ready = True
            else:
                exit_ready = False
                # [team] 云端兜底: 大招已尝试过, 协奏满了很久仍识别不到回路3就直接切人, 不等12s超时
                if self.cloud_con_full_too_long():
                    self.logger.warning('Suisui cloud fallback: leave with full concerto, forte3 not detected')
                    return
            self.click(after_sleep=0.1)
        self.logger.warning('Suisui concerto fill timed out')

    def try_e(self):
        if self.task.find_one(Labels.suisui_e1):
            start = time.time()
            while self.task.find_one(Labels.suisui_e1) and self.time_elapsed_accounting_for_freeze(start) < 2:
                self.send_resonance_key()
                self.sleep(0.05)
            return True

    def cloud_con_full_too_long(self):
        # [team] 仅云端生效: 从本次上场第一次读到协奏满开始计时, 超过 CLOUD_CON_FULL_WAIT 返回 True; PC 恒为 False
        if not self.task.is_browser() or not self.is_con_full():
            return False
        if self.con_full_since <= 0:
            self.con_full_since = time.time()
            return False
        return self.time_elapsed_accounting_for_freeze(self.con_full_since) > self.CLOUD_CON_FULL_WAIT

    def forte_threshold(self):
        # [team] 只有云端(浏览器)放宽阈值, PC 与原版一致
        return self.CLOUD_FORTE_THRESHOLD if self.task.is_browser() else self.FORTE_THRESHOLD

    def forte3_available(self):
        # [team] 阈值改为按运行环境取值
        return bool(self.task.find_one(Labels.suisui_forte3, threshold=self.forte_threshold()))

    def forte2_available(self):
        # [team] 阈值改为按运行环境取值
        return bool(self.task.find_one(Labels.suisui_forte2, threshold=self.forte_threshold()))

    def switch_out(self, con_full=False):
        super().switch_out(con_full=con_full)
        if con_full:
            self.last_forte3_switch = time.time()
            # [team] 已经完整打过一轮, 之后无变奏上场不再"放E就走"(那只是开场快速启动用的)
            self.quick_e_done = True

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        since_last = self.time_elapsed_accounting_for_freeze(self.last_forte3_switch)
        # [team] 固定轴 千咲→穗穗→玄翎。玄翎下场时千咲是MUST、穗穗只给NORMAL: 平时千咲先上, 千咲在16s治疗锁内才轮到穗穗;
        # [team] 这里不套用原版的">40s必切"和"主C带变奏必切", 否则会和千咲的MUST并列, 顺序又交回通用选人器
        current_name = getattr(current_char, 'char_name', None)
        if current_name == Labels.yangyang_sp:
            if since_last < self.FORTE3_SWITCH_LOCKOUT:
                return SwitchPriority.NO
            return SwitchPriority.NORMAL
        if since_last > 40:
            return SwitchPriority.MUST
        elif since_last < self.FORTE3_SWITCH_LOCKOUT:
            return SwitchPriority.NO
        # [team] 千咲下场必接穗穗; 穗穗满协奏下场未满16s时上面已返回NO: 只差2s以内千咲会普攻等到解锁(见千咲 wait_suisui_lock),
        # [team] 差得更多千咲改交玄翎(原版NORMAL), 不会无人可切
        if current_name in (Labels.char_chisa, Labels.char_chisa2):
            return SwitchPriority.MUST
        has_main_dps = any(
            char and char != self and char.is_main_dps
            for char in getattr(self.task, 'chars', [])
        )
        if has_main_dps:
            if current_char and current_char.is_main_dps and has_intro:
                return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)
