import time

# [team] 需要 Labels / SwitchPriority, 用角色名把切人顺序固定为 守岸人→达妮娅→爱弥斯
from src.Labels import Labels
from src.char.BaseChar import BaseChar, SwitchPriority


class Aemeath(BaseChar):
    LIBERATION_COOLDOWN = 25
    LIBERATION_FORCE_DURATION = 30
    LIB2_PREPARE_WINDOW = 8
    INTRO_LIBERATION_DELAY = 14
    # [team] 爆发轴墙钟硬上限(秒): perform_everything 的计时会被重击/长动作条刷新, 误识别时也保证能离场
    TEAM_BURST_HARD_LIMIT = 40
    # [team] 等大招窗口的放宽上限(秒)和 CD 余量(秒), 见 team_wait_window
    TEAM_WAIT_WINDOW_MAX = 22
    TEAM_LIB_CD_MARGIN = 5
    # [team] 不爆发时清理残留重击的上限(秒): 原版这里的 while 没有超时
    TEAM_IDLE_HEAVY_TIME_OUT = 4
    # [team] "本轮第二次解放按二段算"的兜底要求两次解放的起手至少隔这么久(秒), 见 lib
    TEAM_LIB2_MIN_GAP = 1.5

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.enhance_e_cast_this_turn = False
        self.lib2_cast_this_turn = False
        self.must_cast_lib2_this_turn = False
        # [team] 本轮成功解放的次数, 用于二段解放模板漏检时的兜底判定
        self.lib_cast_count_this_turn = 0
        # [team] 本轮第一次成功解放的起手时刻
        self.team_lib1_cast_start = -1

    def lib2_available(self):
        return bool(self.task.find_one('aemeath_lib2', threshold=0.7))

    def waits_for_intro(self):
        # 有副C(爱达千、爱达穗、爱琳莫)时只在变奏入场输出，两个队友都不是副C时由爱弥斯站场输出
        teammates = [char for char in getattr(self.task, 'chars', []) if char and char is not self]
        return len(teammates) != 2 or any(char.is_sub_dps for char in teammates)

    def team_prev_char_name(self):
        # [team] 本场战斗里最后一个离场的队友(与 check_outro 同样按 last_switch_time 取, 但不要求带变奏)
        prev = None
        for char in getattr(self.task, 'chars', []):
            if char and char is not self and (prev is None or char.last_switch_time > prev.last_switch_time):
                prev = char
        if prev is not None and prev.last_switch_time > self.task.combat_start:
            return prev.char_name
        return None

    def team_burst_fallback(self):
        # [team] 固定轴 守岸人→达妮娅→爱弥斯 里, "从达妮娅手里接场"就是爱弥斯的站场爆发位, 不再强求原版的
        # [team] "变奏 + 两个队友增益标记": 那两个标记都要靠"协奏读满后离场"才记, 守岸人或达妮娅的协奏环漏读一次
        # [team] (云端压缩/被打断)原版就整轮空切、大招被饿死。带不带变奏都站场, 等大招的时长仍有上限(见 team_wait_window)。
        # [team] 开战时就在场等"不是从达妮娅接场"的情况仍按原版立刻让位
        if self.team_prev_char_name() != Labels.char_denia:
            return False
        self.logger.info(f'team burst: from Denia, has_intro {self.has_intro}')
        return True

    def do_perform(self):
        self.enhance_e_cast_this_turn = False
        self.lib2_cast_this_turn = False
        # [team] 每轮清零解放计数和第一次解放的起手时刻
        self.lib_cast_count_this_turn = 0
        self.team_lib1_cast_start = -1
        self.must_cast_lib2_this_turn = self.has_all_buff() and self.has_intro
        # [team] 原版只认"变奏+两个队友增益标记都在"; 本队从达妮娅接场即爆发(见 team_burst_fallback)
        if not self.must_cast_lib2_this_turn and self.team_burst_fallback():
            self.must_cast_lib2_this_turn = True
        if not self.must_cast_lib2_this_turn and self.waits_for_intro():
            # [team] 给原版的重击清理循环加超时
            idle_start = time.time()
            while self.has_long_action() and time.time() - idle_start < self.TEAM_IDLE_HEAVY_TIME_OUT:
                if self.handle_heavy():
                    self.sleep(0.3)
            return self.switch_next_char()
        elif self.has_intro:
            self.continues_normal_attack(2.1)

        self.perform_everything()

        self.switch_next_char()

    def lib(self):
        is_lib2 = self.lib2_available()
        # [team] 记下起手时刻, 给下面的间隔判定用
        cast_start = time.time()
        liberated = self.click_liberation(wait_if_cd_ready=0)
        if liberated:
            # [team] 同一轮里第二次成功解放按二段认定(一段→二段; 二段后 CD 按内置常量估计约 25 秒, 未实测):
            # [team] 模板漏检时也能按时收尾离场。click_liberation 的"成功"靠队伍栏消失判断, 云端丢帧可能误报一次,
            # [team] 所以要求与本轮第一次解放的起手隔开 TEAM_LIB2_MIN_GAP 秒, 误报后紧跟着的真一段不会被当成二段
            self.lib_cast_count_this_turn += 1
            if self.lib_cast_count_this_turn == 1:
                self.team_lib1_cast_start = cast_start
            if is_lib2 or (self.lib_cast_count_this_turn >= 2 and (
                    cast_start - self.team_lib1_cast_start >= self.TEAM_LIB2_MIN_GAP)):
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

    def team_wait_window(self):
        # [team] 原版等大招的窗口固定 12 秒。固定轴里守岸人+达妮娅合计只占 15~20 秒, 爱弥斯进场时解放 CD(估计约25秒)
        # [team] 可能还剩十几秒, 按 12 秒窗口会差几秒空手离场、隔一轮才放得出大招; 所以按上次解放时间估出 CD 剩余,
        # [team] 把窗口放宽到 "CD剩余+余量"(不超过上限), 期间她照常 普攻→强化E 站场输出。
        # [team] 估不出(本场还没放过解放)或不是爆发轮时仍是原版 12 秒
        if not self.must_cast_lib2_this_turn or self.last_liberation < self.task.combat_start:
            return 12
        cd_left = self.LIBERATION_COOLDOWN - self.time_elapsed_accounting_for_freeze(self.last_liberation)
        return min(max(12, cd_left + self.TEAM_LIB_CD_MARGIN), self.TEAM_WAIT_WINDOW_MAX)

    def team_window_open(self, start, window):
        # [team] 还没放出一段: 用放宽后的窗口等。一段放出后: 从"一段放完"(或之后更晚的重击刷新点)重新起算原版 12 秒。
        # [team] 不重新起算的话, 一段在第 12 秒之后才放出时循环会立刻超时, 二段(主爆发)还没放就离场;
        # [team] 原版靠解放后那一帧读到重击条来刷新 start, 云端有延迟时那一帧经常还读不到
        if self.lib_cast_count_this_turn > 0:
            return self.time_elapsed_accounting_for_freeze(max(start, self.last_liberation)) < 12
        return self.time_elapsed_accounting_for_freeze(start) < window

    def perform_everything(self):
        start = time.time()
        # [team] 墙钟硬上限: start 会被重击/长动作条不断刷新, 另记一个不刷新的起点
        burst_start = start
        # [team] 放宽后的窗口只用于"等一段解放"; 本轮放过解放后从一段放完起算原版 12 秒(见 team_window_open)
        window = self.team_wait_window()
        while self.team_window_open(start, window) and (
                time.time() - burst_start < self.TEAM_BURST_HARD_LIMIT):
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
        ret = self.task.wait_until(lambda: not self.has_long_action(), time_out=1.2)
        self.task.mouse_up()
        self.sleep(0.01)
        return ret

    def handle_heavy(self):
        if not self.has_long_action():
            return False
        if self.heavy_wait_highlight_down():
            return True
        return False

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # [team] 固定轴: 达妮娅离场必接爱弥斯(带变奏 MUST; 协奏没读满也给 HIGH, 不让通用选择器把场交回守岸人)
        if current_char is not None and current_char.char_name == Labels.char_denia:
            return SwitchPriority.MUST if has_intro else SwitchPriority.HIGH
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def on_combat_end(self, chars):
        self.switch_other_char()
