import time
from src.char.BaseChar import BaseChar, SwitchPriority


class Mornye(BaseChar):
    # [team] 固定轴里莫宁每轮都紧跟爱弥斯上场; 默认 16s 的"满协奏离场锁"按扣除大招动画的时间计, 一轮快的时候还没解锁,
    # 会把爱弥斯的变奏挤给琳奈、打乱顺序。缩到 8s: 仍能挡住"刚下场就被切回", 又不挡正常轮转
    HEALER_FULL_CON_SWITCH_LOCKOUT = 8.0
    # [team] 云端: 回路/长动作条"消失"需稳定这么久才采信
    TEAM_CLOUD_SETTLE = 0.12
    # [team] 云端: 声骸图标需连续暗这么久才算被击飞
    TEAM_ELBOW_CONFIRM = 0.2
    # [team] 云端: 每段空中连段里, 大招图标亮着时最多按这么多次; 放出后不再按
    TEAM_AIR_LIB_MAX_TRY = 2
    # [team] 云端: 地面起飞重击按满内置的 0.6s 后, 回路提示还亮着(重击还没打出)就继续按住, 最多再按这么久
    TEAM_TAKEOFF_HOLD_EXTRA = 0.9

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_heavy = 0
        self.echo_lit_on_air = False
        # [team] 云端击飞确认用: 声骸图标开始变暗的时间(0=当前是亮的或尚未观察)
        self.team_echo_dark_since = 0
        # [team] 云端空中大招的尝试状态(每轮在 do_perform 里重置): 亮图标按过几次/是否已放出/起飞时的那一次盲按是否用掉
        self.team_air_lib_tries = 0
        self.team_air_lib_done = False
        self.team_air_blind_used = False
        # [team] 本轮时间线(每轮在 do_perform 里重置): 入场时间 / 事件列表 / 地面起飞重击按了几次
        self.team_turn_start = 0
        self.team_events = []
        self.team_takeoff_tries = 0

    def team_note(self, what):
        # [team] 记一条本轮事件(相对入场的墙钟秒), 只给离场前那条时间线日志用, 不参与任何判断
        self.team_events.append(f'{what}@{time.time() - self.team_turn_start:.1f}')

    def team_log_turn(self, kind):
        # [team] 每轮离场前记一条 INFO, 下次实跑可以直接从日志核对站场时间: wall=墙钟站场, field=扣掉大招动画后的站场
        # (大招动画期间塔计时器暂停, field 约等于塔计时秒), 后面是各动作相对入场的墙钟时刻。不含随后的切人耗时
        wall = time.time() - self.team_turn_start
        field = self.time_elapsed_accounting_for_freeze(self.team_turn_start)
        self.logger.info(f'Mornye team turn ({kind}): wall {wall:.1f}s field {field:.1f}s (animation {wall - field:.1f}s), '
                         f'intro {int(bool(self.has_intro))} takeoff_tries {self.team_takeoff_tries} '
                         f'air_heavy {int(self.last_heavy >= self.team_turn_start)} '
                         f'con_full {int(bool(self.is_con_full()))} | ' + ' '.join(self.team_events))

    def do_perform(self):
        # [team] 每轮重置时间线记录
        self.team_turn_start = time.time()
        self.team_events = []
        self.team_takeoff_tries = 0
        if self.has_intro:
            self.continues_normal_attack(1.33)
        self.check_f_on_switch = True
        if not self.on_air():
            if self.combo_limit():
                self.logger.debug("perform quick actions")
                if self.click_echo():
                    # [team] 离场前记时间线(下面两处相同)
                    self.team_log_turn('quick echo')
                    return self.switch_next_char()
                elif self.click_resonance()[0]:
                    """地面奶一下，防止主C死亡"""
                    self.team_log_turn('quick e')
                    return self.switch_next_char()
                else:
                    self.continues_normal_attack(0.1)
                    self.team_log_turn('quick attack')
                    return self.switch_next_char()
            self.not_on_air_actions()
            # [team] 时间线: 地面阶段结束的时刻
            self.team_note('ground_end')

        # [team] 每轮重置云端空中大招的尝试状态
        self.team_air_lib_tries = 0
        self.team_air_lib_done = False
        self.team_air_blind_used = False
        # [team] 云端用带短确认的 team_still_on_air, 单帧漏检不至于跳过整段空中连段; PC 等同 on_air()
        if self.team_still_on_air():
            heavy_before = self.last_heavy
            self.on_air_actions()
            # [team] 云端: 空中连段若是因为大招动画晚到(队伍 HUD 消失)而结束, 先等动画播完, 不让切人压在动画上;
            # 这一段还没打出空中重击、动画后人还在空中, 就把连段接完(只此一次, 且不会再按大招)
            if (self.team_wait_late_animation() and self.last_heavy == heavy_before
                    and self.team_still_on_air()):
                self.on_air_actions()
        # [team] 离场前记时间线
        self.team_log_turn('full')
        self.switch_next_char()

    def on_air(self):
        return self.has_long_action2()

    def team_still_on_air(self):
        # [team] 云端压缩视频偶尔单帧匹配不到长动作条, 0.25s 内重新匹配到就仍算在空中; PC 行为与 on_air() 相同
        if self.on_air():
            return True
        if not self.task.is_browser():
            return False
        return bool(self.task.wait_until(self.on_air, time_out=0.25))

    def team_air_heavy(self):
        # [team] 空中重击: PC 原样调用 heavy_click_forte; 云端同样按住, 但回路图标消失需稳定 TEAM_CLOUD_SETTLE 才松手,
        # 松手后人还在空中且 0.25s 内图标又稳定亮起, 说明刚才是漏检、重击没打出, 返回 False 让外层循环重试
        # (否则会白记 23s 连段冷却); 整个重试仍受 on_air_actions 的 10s 上限约束
        check_fun = lambda: self.is_mouse_forte_full() and not self.detect_elbow_strike()
        if not self.task.is_browser():
            return self.heavy_click_forte(check_fun=check_fun)
        if not check_fun():
            return None
        self.task.mouse_down()
        success = self.task.wait_until(lambda: not check_fun(), time_out=2, settle_time=self.TEAM_CLOUD_SETTLE)
        self.task.mouse_up()
        self.sleep(0.05)
        if success and self.on_air() and self.task.wait_until(self.is_mouse_forte_full, time_out=0.25,
                                                              settle_time=0.1):
            self.logger.debug("team_air_heavy: forte still full after release, retry")
            return False
        return success

    def team_air_liberation(self):
        # [team] PC 原样每圈调用 click_liberation。云端(实跑 04:36:20: 图标没亮也每圈盲按 r, 第 3 次按出时动画晚到,
        # 正好压在切人上, 16 次 not in team; 另有 4 次是大招已放出后 CD 漏读又空按 0.5s):
        # 1) 本段空中已放出就不再按; 2) 离开空中状态后不按; 3) 图标亮着时才按, 最多 TEAM_AIR_LIB_MAX_TRY 次,
        #    等生效期间继续点左键; 4) 图标没亮也没 CD 时整段空中只盲按一次(实跑 04:27:17 起飞时这样放出过)
        if not self.task.is_browser():
            return self.click_liberation()
        if self.team_air_lib_done or not self.on_air():
            return False
        if self.liberation_available():
            if self.team_air_lib_tries >= self.TEAM_AIR_LIB_MAX_TRY:
                return False
            self.team_air_lib_tries += 1
            self.team_air_lib_done = bool(self.click_liberation(wait_if_cd_ready=0, send_click=True))
        elif not self.team_air_blind_used and not self.has_cd('liberation'):
            self.team_air_blind_used = True
            self.team_air_lib_done = bool(self.click_liberation())
        if self.team_air_lib_done:
            # [team] 时间线: 大招动画播完的时刻
            self.team_note('lib_end')
        return self.team_air_lib_done

    def team_wait_late_animation(self):
        # [team] 仅云端: 空中连段结束时队伍 HUD 不在, 说明有动画在播(多半是按了没立刻生效的大招), 等它播完(上限 6s)
        if not self.task.is_browser() or self.task.in_team()[0]:
            return False
        # [team] 单帧没认到队伍 HUD 不算, 0.2s 内又认到就照常切人
        if self.task.wait_until(lambda: self.task.in_team()[0], time_out=0.2):
            return False
        self.logger.info('Mornye team: party HUD hidden after air combo, wait for the animation before switching')
        self.team_air_lib_done = True
        self.task.wait_until(lambda: self.task.in_team()[0], time_out=6, pre_action=self.check_combat)
        return True

    def on_air_actions(self):
        self.echo_lit_on_air = False
        # [team] 每次进入空中连段重置云端击飞确认计时
        self.team_echo_dark_since = 0
        self.logger.debug("on_air start attacking")
        # [team] 时间线: 空中连段开始的时刻
        self.team_note('air')
        start = time.time()
        while (
                time.time() - start < 10
                and self.team_still_on_air()  # [team] 云端单帧漏检不当作落地
        ):
            if self.detect_elbow_strike():
                self.logger.debug("Detected an elbow strike, attempting to reset.")
                # [team] 时间线: 判定被击飞的时刻
                self.team_note('elbow')
                self.task.wait_until(lambda: not self.detect_elbow_strike(),
                                     post_action=lambda: self.continues_right_click(0.05), time_out=1.5)
            # [team] 改用 team_air_liberation(PC 等同原 click_liberation, 云端限次且只在空中按)
            self.team_air_liberation()
            if self.on_air() and self.is_mouse_forte_full():
                self.logger.debug("mouse forte full, heavy attack")
                # [team] 时间线: 空中重击按下的时刻
                self.team_note('air_heavy')
                # [team] 改用 team_air_heavy(PC 等同原 heavy_click_forte, 云端带松手确认)
                if self.team_air_heavy():
                    if self.detect_elbow_strike():
                        continue
                    # 协奏未满则先普攻补满（最多 2s），仍不满再放声骸
                    # [team] 这 1.5s 的等待保持不点左键(第三次实跑录像核对过, 没有改行为): 它正好盖住空中重击自己的动画
                    # (按下后约 2.0~2.3s 最后一击落地, 协奏在那一击才满; 3 轮分别等了 1.38s/0.03s/0.96s), 期间人被动画锁住,
                    # 点左键打不出东西, 也没法确认不会顶掉最后一击(伤害+治疗+协奏都在这一击上); 动画结束仍不满时, 下面的循环本来就接着普攻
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
                # [team] 云端不先闪避: 两次实跑的开场(无变奏)都是"闪避后紧接的第一次重击没起飞, 回路提示原样亮着,
                # 不带闪避的第二次重击才起飞"(05:02:10.7→12.2, 15:53:54.5→55.7), 每次白费约 1.25s。PC 保持原样
                if try_douge and not self.task.is_browser():
                    self.task.click(key="right")
                    try_douge = False
                # [team] 改用 team_ground_heavy(PC 等同原 heavy_attack; 云端按到回路提示消失或已升空)
                self.team_ground_heavy()
                self.sleep(0.3)

    def team_ground_heavy(self):
        # [team] 地面起飞重击。PC: 内置 heavy_attack()(固定按 0.6s)。云端: 同样先按满 0.6s, 之后回路提示还亮着就说明
        # 重击还没打出(被上一个动作的后摇挡住), 继续按住到提示消失或已升空, 最多再按 TEAM_TAKEOFF_HOLD_EXTRA;
        # 按住的时长不会短于内置, 没起飞时外层循环照旧会重试。按住期间若战斗结束(sleep 抛出异常)也保证松开鼠标
        self.team_takeoff_tries += 1
        if not self.task.is_browser():
            return self.heavy_attack()
        self.check_combat()
        self.logger.debug('heavy attack start')
        self.task.mouse_down()
        try:
            self.sleep(0.6)
            self.task.wait_until(lambda: self.on_air() or not self.is_mouse_forte_full(),
                                 time_out=self.TEAM_TAKEOFF_HOLD_EXTRA)
        finally:
            self.task.mouse_up()
        self.sleep(0.01)
        self.logger.debug('heavy attack end')

    def on_combat_end(self, chars):
        self.switch_other_char()

    def combo_limit(self):
        return self.time_elapsed_accounting_for_freeze(self.last_heavy) < 23

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # [team] 固定轴 爱弥斯→莫宁: 爱弥斯离场不论有没有读到满协奏都先回莫宁(原逻辑只在带变奏时强制,
        # 协奏漏读时通用选择器会按增益剩余时间乱选)。莫宁处于满协奏离场锁时由选择器自动落到琳奈, 不会无人可切
        if current_char and current_char.char_name == 'char_aemeath':
            return SwitchPriority.MUST
        # [team] 固定轴 琳奈→爱弥斯: 琳奈离场时莫宁降为 LOW, 让爱弥斯(NORMAL)稳定接到琳奈的变奏/延奏,
        # 不被"莫宁增益标记缺失"抢走; 用 LOW 而不是 NO, 战斗前后"切到治疗"仍能选中莫宁
        if current_char and current_char.char_name == 'char_linnai':
            return SwitchPriority.LOW
        if has_intro and current_char and current_char.char_name in {'char_aemeath', 'char_qingxiao'}:
            return SwitchPriority.MUST
        from src.char.Linnai import Linnai
        if has_intro and current_char and self.task.has_char(Linnai) and current_char.char_name != 'char_linnai':
            return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def detect_elbow_strike(self):
        # 声骸图标在空中亮过再变暗才算被击飞，起飞过渡中或空中不能放的声骸图标本来就是暗的
        if self.available('echo', check_color=True):
            self.echo_lit_on_air = True
            # [team] 图标亮着, 清掉云端的变暗计时
            self.team_echo_dark_since = 0
            return False
        if self.echo_lit_on_air and self.task.is_browser():
            # [team] 云端: 压缩视频会让声骸图标单帧读成暗, 从第一次读到暗起、中间没有再读到亮、且已过 TEAM_ELBOW_CONFIRM
            # (保证不是同一帧)才算被击飞, 避免误闪避耗耐力掉出空中; PC 走下面的原逻辑
            now = time.time()
            if self.team_echo_dark_since == 0:
                self.team_echo_dark_since = now
            return now - self.team_echo_dark_since >= self.TEAM_ELBOW_CONFIRM
        return self.echo_lit_on_air
