import time

# [team] 用 Labels.char_denia 认出达妮娅, 判断她在上次爆发之后是否重新给过延奏
from src.Labels import Labels
from src.char.BaseChar import BaseChar


class Aemeath(BaseChar):
    LIBERATION_COOLDOWN = 25
    LIBERATION_FORCE_DURATION = 30
    LIB2_PREPARE_WINDOW = 8
    INTRO_LIBERATION_DELAY = 14
    # [team] 兜底: 距上次爆发(或开战)超过此秒数, 连变奏都不再要求(协奏环在云端一直读不满时防止大招永远放不出)
    BURST_FALLBACK_ANY = 60
    BURST_FALLBACK_ANY_CLOUD = 45
    # [team] 云端(浏览器)一轮更慢, 队友增益计时多给的宽限秒数; PC 不加宽限, 与内置 has_all_buff 一致
    CLOUD_BUFF_GRACE = 6
    # [team] 空过(不爆发)时处理长按重击提示的总时长上限, 内置的 while 没有超时
    PASS_HEAVY_TIME_OUT = 4.0
    # [team] 单次爆发在场时间硬上限: 内置 12s 计时会被长按重击不断重置, 模板误报时没有总上限; 无治疗队不允许无限站场
    BURST_HARD_TIME_OUT = 25

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.enhance_e_cast_this_turn = False
        self.lib2_cast_this_turn = False
        self.must_cast_lib2_this_turn = False
        # [team] 本次上场已放出的大招次数: 同一次上场的第二个大招必然是二段, 用来兜底 aemeath_lib2 模板在云端漏识别
        self.lib_cast_count_this_turn = 0
        # [team] 上一次爆发流程结束的时间, 供兜底计时和"达妮娅是否重新给过延奏"判断
        self.last_burst_time = -1

    def reset_state(self):
        # [team] 重新读队/战斗结束时清掉爆发计时, 之后兜底改从 combat_start 起算
        super().reset_state()
        self.last_burst_time = -1

    def lib2_available(self):
        return bool(self.task.find_one('aemeath_lib2', threshold=0.7))

    def waits_for_intro(self):
        # 有副C(爱达千、爱达穗、爱琳莫)时只在变奏入场输出，两个队友都不是副C时由爱弥斯站场输出
        teammates = [char for char in getattr(self.task, 'chars', []) if char and char is not self]
        return len(teammates) != 2 or any(char.is_sub_dps for char in teammates)

    def teammate_buff_active(self, char):
        # [team] 等价于内置 char.has_buff(); 仅云端(浏览器)多给 CLOUD_BUFF_GRACE 秒, 避免整轮慢一两秒就放弃爆发
        if char.buff_time <= 0 or char.last_buff_time <= 0:
            return False
        grace = self.CLOUD_BUFF_GRACE if self.task.is_browser() else 0
        return self.time_elapsed_accounting_for_freeze(char.last_buff_time) < char.buff_time + grace

    def team_buffs_ready(self):
        # [team] 替代内置 has_all_buff(): 条件相同(变奏入场 + 两名队友增益都在), 另外要求达妮娅的延奏发生在上次爆发之后,
        # [team] 否则千咲延奏后空过的这一下会被达妮娅上一轮残留的 14s 标记骗成"增益齐了", 跳过达妮娅直接爆发(此时大招还在 CD)
        if not self.has_intro:
            return False
        teammates = [char for char in getattr(self.task, 'chars', []) if char and char is not self]
        if len(teammates) != 2:
            return False
        for char in teammates:
            if not self.teammate_buff_active(char):
                return False
            if char.char_name == Labels.char_denia and char.last_buff_time <= self.last_burst_time:
                return False
        return True

    def denia_intro_ready(self):
        # [team] 本次变奏来自达妮娅(本队唯一的副C)的延奏: 她的延奏增益此刻就在爱弥斯身上, 这正是要保护的主爆发窗口,
        # [team] 即使千咲的 20s 标记已过期也直接爆发(空过只会白白浪费这次延奏); 爆发后千咲必然"轮到", 顺序自动回到固定轴。
        # [team] 千咲延奏入场(空过位)不满足这条, 所以不会像旧的"变奏+距上次爆发 N 秒"兜底那样在达妮娅上场前把大招交掉
        return bool(self.has_intro and self.has_sub_dps_intro)

    def burst_fallback(self):
        # [team] 有上限的兜底: 协奏/增益标记在云端漏读时, 内置条件会让爱弥斯一直空过、大招永远放不出;
        # [team] 这里按"距上次爆发(没有则距开战)多久"放行, 每次爆发流程结束都会重置计时, 所以最多每 N 秒触发一次
        anchor = max(self.last_burst_time, getattr(self.task, 'combat_start', 0) or 0)
        if anchor <= 0:
            return False
        elapsed = self.time_elapsed_accounting_for_freeze(anchor)
        cloud = self.task.is_browser()
        any_limit = self.BURST_FALLBACK_ANY_CLOUD if cloud else self.BURST_FALLBACK_ANY
        if elapsed >= any_limit:
            self.logger.info(f'Aemeath burst fallback, {elapsed:.1f}s since last burst, has_intro {self.has_intro}')
            return True
        return False

    def do_perform(self):
        self.enhance_e_cast_this_turn = False
        self.lib2_cast_this_turn = False
        # [team] 每次上场清零大招计数
        self.lib_cast_count_this_turn = 0
        # [team] 内置: self.has_all_buff() and self.has_intro; 这里换成 team_buffs_ready(), 再加"达妮娅延奏入场必爆发"和有上限的兜底
        self.must_cast_lib2_this_turn = (self.team_buffs_ready() or self.denia_intro_ready()
                                         or self.burst_fallback())
        if not self.must_cast_lib2_this_turn and self.waits_for_intro():
            # [team] 内置 while 没有超时, 长按提示模板误报时会一直卡在场上; 加总时长上限
            heavy_start = time.time()
            while self.has_long_action() and time.time() - heavy_start < self.PASS_HEAVY_TIME_OUT:
                if self.handle_heavy():
                    self.sleep(0.3)
            return self.switch_next_char()
        elif self.has_intro:
            self.continues_normal_attack(2.1)

        self.perform_everything()

        # [team] 记录本次爆发流程结束时间(无论二段是否放出), 兜底计时从这里重新开始
        self.last_burst_time = time.time()
        self.switch_next_char()

    def lib(self):
        is_lib2 = self.lib2_available()
        liberated = self.click_liberation(wait_if_cd_ready=0)
        if liberated:
            # [team] 同一次上场的第二个大招必然是二段: 模板漏识别时也能按时收尾离场, 不用再干等 12s 超时
            self.lib_cast_count_this_turn += 1
            if is_lib2 or self.lib_cast_count_this_turn >= 2:
                self.lib2_cast_this_turn = True
        return liberated

    def record_enhance_e(self):
        self.enhance_e_cast_this_turn = True

    def required_action_pending(self):
        return (self.has_intro and not self.enhance_e_cast_this_turn) or (
                self.must_cast_lib2_this_turn and not self.lib2_cast_this_turn)

    def continue_after_action(self, start):
        if self.has_long_action():
            return time.time()
        if self.required_action_pending():
            return start
        return None

    def perform_everything(self):
        start = time.time()
        # [team] 记录本次爆发起点, 配合 BURST_HARD_TIME_OUT 给整段流程一个不会被重置的总上限
        turn_start = start
        while self.time_elapsed_accounting_for_freeze(start) < 12:
            if self.time_elapsed_accounting_for_freeze(turn_start) > self.BURST_HARD_TIME_OUT:
                return
            self.cycle_start()
            if self.handle_heavy():
                start = time.time()
                if not self.f_break():
                    self.sleep(0.1)
                self.check_combat()
                continue
            if self.lib():
                if self.lib2_cast_this_turn:
                    return
                action_performed = True
            elif self.enhance_e_available():
                if self.click_resonance(has_animation=True, send_click=True, animation_min_duration=0.5,
                                        time_out=1.5)[0]:
                    self.record_enhance_e()
                    self.click_echo(time_out=0)
                    self.task.next_frame()
                self.lib()
                if self.lib2_cast_this_turn:
                    return
                action_performed = True
            else:
                self.click()
                action_performed = False
            if action_performed:
                start = self.continue_after_action(start)
                if start is None:
                    return
            self.cycle_sleep()

    def enhance_e_available(self):
        return self.task.find_one('aemeath_e1', threshold=0.7) or self.task.find_one('aemeath_e2',
                                                                                     threshold=0.7)

    def heavy_wait_highlight_down(self):
        self.task.mouse_down()
        # [team] 等待期间战斗结束会抛异常, 内置此时不松鼠标; 用 try/finally 保证松键, 其余不变
        try:
            ret = self.task.wait_until(lambda: not self.has_long_action(), time_out=1.2)
        finally:
            self.task.mouse_up()
        self.sleep(0.01)
        return ret

    def handle_heavy(self):
        if not self.has_long_action():
            return False
        if self.heavy_wait_highlight_down():
            return True
        return False

    def on_combat_end(self, chars):
        self.switch_other_char()
