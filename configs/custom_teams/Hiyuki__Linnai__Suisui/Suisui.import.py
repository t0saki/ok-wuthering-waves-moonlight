import time

from src.Labels import Labels
from src.char.BaseChar import BaseChar, SwitchPriority


class Suisui(BaseChar):
    ATTACK_INTERVAL = 0.1
    FORTE_TIMEOUT = 26.0
    CONCERTO_TIMEOUT = 12.0
    FORTE3_SWITCH_LOCKOUT = 16.0
    MAIN_DPS_FORTE3_SWITCH_LOCKOUT = 32
    # [team] 以下 CLOUD_* 仅云端(is_browser)使用, PC 完全走内置数值
    # [team] 云端回路3 等待上限 (秒): 本队没有护盾, 不让穗穗在漏检时站满内置的 26 秒
    CLOUD_FORTE_TIMEOUT = 20.0
    # [team] 云端攒回路阶段在场超过这么久 (秒) 仍没读到回路3 时, 回路3 模板阈值才从 0.75 放宽到 CLOUD_FORTE_THRESHOLD
    # (放完大招后的协奏阶段不受此限, 云端从第一帧起就用放宽阈值, 但同时要求协奏已满)
    CLOUD_LENIENT_AFTER = 8.0
    # [team] 云端放宽后的回路3 阈值 (17x22 的小模板在压缩视频下分数偏低), 放宽时要求连续两帧命中
    CLOUD_FORTE_THRESHOLD = 0.7
    # [team] 云端在场超过这么久 (秒) 且协奏已满时, 不再等回路3, 直接进入放大招/切人阶段
    CLOUD_CON_FULL_AFTER = 12.0
    # [team] 云端协奏满后最多再等回路3 这么久 (秒)
    CLOUD_CON_FULL_GRACE = 2.0
    # [team] PC/云端通用: 无协奏上场且距上一次整套(含超时的整套)结束不到这么久 (秒) 时, 保留内置的 "E 完就走";
    # 防止绯雪约 1 秒就下场、或上一套协奏超时后, 穗穗又被 MUST 叫回来连着站一整套(PC 最长 26+12 秒)把绯雪晾在场下
    NO_INTRO_FULL_SET_GAP = 20.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_forte3_switch = -1
        self.should_heavy = False
        # [team] 本场战斗穗穗是否已经上过场 (只有首次上场保留内置的 "E 完就走" 快速起手)
        self.visited = False
        # [team] 上一次整套(非 "E 完就走")结束的时间, -1 表示本场还没打过整套
        self.last_full_set = -1
        # [team] 本次上场是否以 "E 完就走" 结束
        self.quick_e_exit = False

    def reset_state(self):
        super().reset_state()
        self.last_forte3_switch = -1
        self.should_heavy = False
        # [team] 每场战斗重新计
        self.visited = False
        self.last_full_set = -1
        self.quick_e_exit = False

    def do_perform(self):
        if not self.should_heavy:
            self.should_heavy = self.has_intro
        # [team] 每次上场先清掉 "E 完就走" 标记
        self.quick_e_exit = False
        self.perform_forte3_rotation()
        # [team] 标记本场已上过场
        self.visited = True
        # [team] 只有整套(成功或超时)才记时间; "E 完就走" 不刷新, 否则连续的快速上场会让穗穗一直打不了整套(断治疗)
        if not self.quick_e_exit:
            self.last_full_set = time.time()
        self.switch_next_char()

    def perform_forte3_rotation(self):
        start = time.time()
        # [team] 云端缩短回路3 等待上限; PC 仍是内置 FORTE_TIMEOUT
        forte_timeout = self.CLOUD_FORTE_TIMEOUT if self.task.is_browser() else self.FORTE_TIMEOUT
        # [team] 本次上场是否已经用 try_e 按过 E
        e_done = False
        # [team] 无协奏上场时是否沿用内置的 "E 完就走": 本场首次上场, 或上一次整套刚结束不到 NO_INTRO_FULL_SET_GAP 秒
        quick_e = (not self.visited
                   or self.time_elapsed_accounting_for_freeze(self.last_full_set) < self.NO_INTRO_FULL_SET_GAP)
        if self.should_heavy:
            if self.has_intro:
                self.heavy_attack(1.5)
            self.click_resonance()
            self.should_heavy = False
        while self.time_elapsed_accounting_for_freeze(start) < forte_timeout:
            # [team] 云端久等不到回路3 时放宽阈值 (lenient 只在云端起作用, PC 上 forte3_available 与内置相同)
            lenient = self.time_elapsed_accounting_for_freeze(start) >= self.CLOUD_LENIENT_AFTER
            if self.forte3_available(lenient):
                self.logger.debug('forte3 available')
                break
            # [team] 同上, 只是把 lenient 传给 forte3_available (回路2 阈值不变)
            elif self.forte2_available() or self.forte3_available(lenient):
                self.logger.debug('forte2 available')
                for i in range(7):
                    # [team] 同上, 传入 lenient
                    if self.forte3_available(lenient):
                        break
                    self.click(after_sleep=0.1)
                break
            # [team] 云端兜底: 在场够久且协奏已满就不再死等回路3 (PC 恒为 False)
            if self.cloud_con_full_fallback(start):
                self.logger.info('Suisui cloud fallback: concerto full without forte3')
                break
            self.cycle_start()
            # [team] 加 e_done: 非首次的无协奏上场只按一次 E, 之后继续普攻攒回路
            if not self.has_intro and not e_done:
                if self.try_e():
                    # [team] 固定轮转里穗穗每轮只上一次场: 本场首次上场、或上一次整套刚结束不久(quick_e)时保留内置的 E 完就走,
                    # 其余情况即使绯雪没带协奏切过来, 也要打完整套拿到延奏(治疗+增伤), 否则这一轮就没有延奏
                    if quick_e:
                        self.quick_e_exit = True
                        # do_perform switches once after this returns; switching here too
                        # sent a second switch from a character no longer on field.
                        return
                    e_done = True
            self.click()
            self.cycle_sleep(self.ATTACK_INTERVAL)
        else:
            self.logger.warning('Suisui forte3 detection timed out')
            return

        liberation_clicked = False
        # [team] 云端: 记录协奏开始读满的时间
        con_full_since = 0
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < self.CONCERTO_TIMEOUT:
            if not liberation_clicked:
                liberation_clicked = self.click_liberation(wait_if_cd_ready=0)
                if liberation_clicked:
                    self.task.next_frame()
                    continue
            # [team] 这里已过了起手阶段, 云端直接用放宽阈值 (PC 上参数无效, 与内置相同)
            if self.is_con_full() and self.forte3_available(True):
                return
            # [team] 云端: 协奏已连续读满 CLOUD_CON_FULL_GRACE 秒但回路3 一直读不到, 就带着延奏走, 不站满 12 秒
            if self.task.is_browser() and self.is_con_full():
                if con_full_since == 0:
                    con_full_since = time.time()
                elif time.time() - con_full_since > self.CLOUD_CON_FULL_GRACE:
                    self.logger.info('Suisui cloud fallback: leave with concerto full, forte3 not confirmed')
                    return
            else:
                con_full_since = 0
            self.click(after_sleep=0.1)
        self.logger.warning('Suisui concerto fill timed out')

    def cloud_con_full_fallback(self, start):
        # [team] 新增: 仅云端; 在场 ≥ CLOUD_CON_FULL_AFTER 秒且协奏连续两帧读满时返回 True
        if not self.task.is_browser():
            return False
        if self.time_elapsed_accounting_for_freeze(start) < self.CLOUD_CON_FULL_AFTER:
            return False
        if not self.is_con_full():
            return False
        self.task.next_frame()
        return bool(self.is_con_full())

    def try_e(self):
        if self.task.find_one(Labels.suisui_e1):
            start = time.time()
            while self.task.find_one(Labels.suisui_e1) and self.time_elapsed_accounting_for_freeze(start) < 2:
                self.send_resonance_key()
                self.sleep(0.05)
            return True

    def forte3_available(self, lenient=False):
        # [team] 新增 lenient 参数: 仅云端且 lenient 时用放宽阈值并要求连续两帧都命中(过滤单帧误报);
        # PC 或 lenient=False 时与内置完全相同 (阈值 0.75)
        if lenient and self.task.is_browser():
            if not self.task.find_one(Labels.suisui_forte3, threshold=self.CLOUD_FORTE_THRESHOLD):
                return False
            self.task.next_frame()
            return bool(self.task.find_one(Labels.suisui_forte3, threshold=self.CLOUD_FORTE_THRESHOLD))
        return bool(self.task.find_one(Labels.suisui_forte3, threshold=0.75))

    def forte2_available(self):
        return bool(self.task.find_one(Labels.suisui_forte2, threshold=0.75))

    def switch_out(self, con_full=False):
        super().switch_out(con_full=con_full)
        if con_full:
            self.last_forte3_switch = time.time()

    def team_has(self, char_name):
        # [team] 新增: 队里(除自己外)是否有指定角色, 用 char_name 判断, 不依赖其他自定义文件的私有属性
        return any(char and char is not self and char.char_name == char_name
                   for char in getattr(self.task, 'chars', []))

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # [team] 固定轮转 穗穗→琳奈→绯雪: 琳奈延奏只给入场者且时间最短, 必须直接交给绯雪, 所以琳奈下场时穗穗不接场
        # (内置的 "超过 40 秒 MUST" 会在这里把琳奈延奏抢走); 仅当绯雪在队时生效, 保证不会出现候选全是 NO
        if current_char and current_char.char_name == 'char_linnai' and self.team_has('char_hiyuki'):
            return SwitchPriority.NO
        since_last = self.time_elapsed_accounting_for_freeze(self.last_forte3_switch)
        if since_last > 40:
            return SwitchPriority.MUST
        elif since_last < self.FORTE3_SWITCH_LOCKOUT:
            return SwitchPriority.NO
        has_main_dps = any(
            char and char != self and char.is_main_dps
            for char in getattr(self.task, 'chars', [])
        )
        if has_main_dps:
            # [team] 去掉 has_intro 条件: 绯雪下场固定先交给穗穗(上面的 16 秒锁定仍生效, 锁定期内会改上琳奈),
            # 避免绯雪协奏没读满时由通用选择器决定顺序、有时跳过穗穗导致治疗和 30 秒增伤断档;
            # 无协奏上场是否打整套由 perform_forte3_rotation 里的 quick_e 决定(整套刚打完不久就只 E 一下)
            if current_char and current_char.is_main_dps:
                return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)
