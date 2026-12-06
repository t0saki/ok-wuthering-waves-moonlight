import time

from src.Labels import Labels
from src.char.BaseChar import BaseChar, SwitchPriority


class Suisui(BaseChar):
    ATTACK_INTERVAL = 0.1
    FORTE_TIMEOUT = 26.0
    CONCERTO_TIMEOUT = 12.0
    FORTE3_SWITCH_LOCKOUT = 16.0
    MAIN_DPS_FORTE3_SWITCH_LOCKOUT = 32
    # [team] 云端(浏览器)下回路小模板的匹配阈值: 压缩画面分数偏低, 由内置 0.75 放宽到 0.60; PC 仍用 0.75。
    # run3 回放(穗穗在场 104 帧, 框架原函数打分): 回路2 显示时 0.70-0.86(刚出现/淡入的两帧 0.616、0.646), 不显示时最高 0.512;
    # 回路3 显示时 0.71-0.81(刚出现的一帧 0.605), 不显示时最高 0.497(只有回路2 时它也有 0.43-0.50)。0.70 贴着显示时的下沿, 0.60 两边各留约 0.1
    CLOUD_FORTE_THRESHOLD = 0.6
    # [team] 云端: 大招后见过的回路2/3 连续消失满此时长(秒)才算"回路已被消耗"(单帧漏检不算), 此时协奏已满就不再等回路3
    CLOUD_FORTE_GONE_TIME = 0.4
    # [team] 云端兜底: 攒回路超过此时长(秒)仍识别不到回路2/3但协奏已满, 视为模板漏检, 直接放大招交给绯雪
    CLOUD_FORTE_FALLBACK_TIME = 14.0
    # [team] 云端兜底: 大招后协奏已满但回路3仍识别不到时, 最多再补此时长(秒)普攻就离场
    CLOUD_FORTE3_GRACE = 4.0
    # [team] 无变奏入场放完 E1 后接的重击时长(秒), 沿用上游旧版(09a7c37a)留场打法的 1.5s
    NO_INTRO_HEAVY_TIME = 1.5
    # [team] 无变奏入场的在场总预算(秒, 从本次轮转开始计, 已扣大招冻结): 留场打法不能像内置变奏流程那样最坏占场 26+12s,
    # 超过预算仍没等到回路3就直接进大招阶段, 协奏阶段也只用剩余预算
    NO_INTRO_FIELD_TIME_OUT = 12.0
    # [team] 无变奏入场时协奏阶段至少保留的时长(秒): 预算已用尽时仍留出放大招、读一次协奏的时间, 然后一定离场
    NO_INTRO_CON_MIN_TIME = 3.0
    # [team] 濯雨时窗口: 回路(芳菲信)只在变奏入场后的 15s 内能攒、能保留, 到点清空, 延奏离场时消耗。变奏入场(last_perform 起, 已扣大招
    # 冻结)满 INTRO_WINDOW_LEAVE 秒还没到回路3 就不再等: 协奏已满立刻离场, 赶在清空前把手上的回路交给延奏; 协奏没满最多再打到
    # INTRO_WINDOW_END 秒, 之后不管协奏多少都离场(回路已清空, 再等也攒不回来)。PC 也生效。
    # run3 S4: 入场 04:52:19.17, 大招过场冻结 4.19s, 回路2 在 04:52:38.14-38.68 之间被清空, 折算入场后 14.8-15.3s; 当时一直等到 04:52:40.6
    INTRO_WINDOW_LEAVE = 14.0
    INTRO_WINDOW_END = 15.0
    # [team] run4: 该离场时大招冷却只剩不超过这么久(秒), 就边普攻边等它转好、放掉再离场。S2 16:04:00.6 离场时还差 0.8s,
    # S4 16:05:32.2 离场时还差约 0.6s, 两轮都没放大招。大招有过场(约 4.2s, 塔计时不走), 多等的这点时间继续普攻
    LIBERATION_WAIT_MAX = 1.5
    # [team] run4: 等大招冷却时, 在估计的转好时刻之后再多等的余量(秒), 到点还没放出就离场
    LIBERATION_WAIT_EXTRA = 0.6
    # [team] run4 复核: 冷却读数之间"对得上"的容差(秒, 比较的是各自折算出的转好时刻)。S2 16:03:55.8-58.0 的 9 次读数
    # (4.8/4.5/4.3/4.0/3.7/3.4/2.9/2.7)折算出的转好时刻彼此只差 0.03s, 中间那次误读 1.1 差了 2.0s
    LIB_CD_AGREE = 0.6
    # [team] run4 复核: 连续这么多次读数对得上才记成"转好时刻"。云端框架会把上一次读数顺延一帧, 误读后面可能跟着一个由它推出来的数,
    # 所以两次不够, 取 3(其中至少两次是真读到的)
    LIB_CD_READS = 3
    # [team] run5 结构开关(整个队伍包只有这一个, 千咲和绯雪的文件里没有随它变化的代码): "compact" = 新流程(默认),
    # "legacy" = run4 之后装的 2026.12.06-4 流程, 一步不差。想切回去只改下面引号里这一个词。compact 相对 legacy 只多四件事, 都写着 [team] run5:
    # ① 以为是变奏入场、其实没进濯雨时(E 位出现醒春潮图标)时, 按 E 进濯雨时再攒回路(legacy 会普攻 9-11s 干等一个不会出现的回路);
    # ② 云端: 协奏第一次读满后再普攻 CON_CONFIRM_TIME 秒才离场(读数在约 97% 就报满, run4 三次靠普攻攒满的离场都没触发延奏);
    # ③ 云端: 攒回路阶段"看到回路3"要在 0.3s 内复核到 0.68 分以上; ④ 回路3 已到而协奏没满时放一次声骸(PC 也放)。
    TEAM_STRUCTURE = "compact"
    # [team] run5(compact, 仅云端): 协奏读满后还要继续普攻这么久(秒)才当它真的满了。run4 的 S2 16:04:00.5、S4 16:05:32.1、
    # S6 16:07:26.7 都是读到满就切人, 画面上环的顶部还缺一小段(约 97%), 三次都没有延奏: 下一次进场协奏环原样是满的,
    # 绯雪头上也没有延奏的增益图标; 另外四次(进场就带着满协奏, 或者大招的 +20 补过头)都有。普攻每秒约涨 8-9%, 缺 3% 约 0.35s
    CON_CONFIRM_TIME = 0.8
    # [team] run5(compact): 放大招前协奏读数不低于此值时, 大招自带的 +20 协奏必然把它补过头, 这一轮不用再等 CON_CONFIRM_TIME
    # (S6: 大招前 0.68, 过场后 0.89, 正好 +0.21)。run5 复核: 0.85 → 0.88。云端环的读数相邻两帧能差 0.07 左右
    # (S4 16:05:29.2-30.8 依次读到 0.79/0.75/0.69/0.86), 实际 0.78 读成 0.85 时 +20 只到 0.98, 还是差一点; 读数在 0.85-0.88 的回合照常确认
    CON_LIB_OVERSHOOT = 0.88
    # [team] run5(compact): 回路3 已到、协奏还没满的那段普攻里放一次声骸(参考轴: 大招 → 声骸 → 延奏; run4 整场穗穗的声骸一次没用,
    # 图标一直是亮的)。只按一下、不等动画。声骸给多少协奏、动画多长都没实测过, 游戏里不合适就把它改成 False, 其余不受影响。
    # run5 复核: 这一条不分云端和 PC, compact 下 PC 也会放; 下次实跑看回合汇总日志里 echo True 的回合有没有比别的回合慢
    USE_ECHO = True
    # [team] run5 复核(compact, 仅云端): 攒回路阶段确认"回路3"用的分数线和最长复核时间(秒)。误报不是孤立的单帧:
    # S3 16:04:44.8-47.3 回路3 模板的分数一直贴着 0.60 的阈值晃(0.59/0.58/0.60/0.54/0.56/0.60, 浣尘时水云息满的那根尖刺条),
    # S6 16:07:12.04 一帧 0.64(Boss 的紫色闪光), 只要求"下一帧还在"挡不住。真的回路3 稳定显示时是 0.71-0.82(刚淡入的一帧 0.58-0.62)。
    # 现在要求复核期间每次都不低于阈值, 并且至少一次不低于 CLOUD_FORTE3_SURE 才算; 复核期间照常普攻, 不空站
    CLOUD_FORTE3_SURE = 0.68
    FORTE3_CONFIRM_TIME = 0.3

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_forte3_switch = -1
        self.should_heavy = False
        # [team] run4: 最近一次读到的大招冷却数字折算出的"转好时刻"(墙钟), 0 表示没有记录; 见 liberation_cd_left
        self.lib_ready_at = 0
        # [team] run4 复核: 还没记成"转好时刻"的候选读数: 折算的转好时刻、已连续对上的次数、最近一次计数的时刻
        self.lib_cd_cand = 0
        self.lib_cd_reads = 0
        self.lib_cd_read_time = 0
        # [team] run5(compact): 本回合协奏第一次读满的时刻(0 = 还没读满), 以及"大招已把协奏补过头、不用再确认"
        self.con_full_at = 0
        self.con_sure = False
        # [team] run5(compact): 本回合的记录, 只用于回合末那条汇总日志
        self.turn_e1 = False
        self.turn_lib = False
        self.turn_echo = False
        # [team] run7(只加日志, 不参与任何判断): 本回合按大招前的协奏读数(-1 = 没有读数: 大招没放, 或不是云端 compact), 以及这次大招
        # 是不是在"协奏读满以后等冷却"那条路(wait_and_cast_liberation)里放的。run6 的 S3/S4 都因为读数低于 CON_LIB_OVERSHOOT 多等了
        # 0.8s 确认(日志 23:30:36.803、23:31:31.772), 但读数本身没记下来, 没法判断那条线能不能降
        self.turn_con_before = -1
        self.turn_lib_late = False
        # [team] run5 复核(compact): 本回合补按醒春潮的时刻(0 = 没补按), 濯雨时窗口从它算起; 见 intro_window_elapsed
        self.drizzle_start = 0
        # [team] run5 复核(compact): 本回合"协奏刚读满就先去等大招"已经试过一次, 见 concerto_ready
        self.lib_wait_done = False

    def reset_state(self):
        super().reset_state()
        self.last_forte3_switch = -1
        self.should_heavy = False
        # [team] run4: 战斗重置时一起清掉
        self.lib_ready_at = 0
        self.lib_cd_reads = 0

    def do_perform(self):
        if not self.should_heavy:
            self.should_heavy = self.has_intro
        # [team] run5(compact): 每回合开头清掉上一回合的协奏确认状态和记录; legacy 下这几个量没人用
        self.con_full_at = 0
        self.con_sure = False
        self.turn_e1 = False
        self.turn_lib = False
        self.turn_echo = False
        self.drizzle_start = 0
        self.lib_wait_done = False
        # [team] run7(只加日志): 这两个只给回合汇总用, 每回合清掉
        self.turn_con_before = -1
        self.turn_lib_late = False
        self.perform_forte3_rotation()
        # [team] run5(compact): 每回合一条汇总, 用来在游戏里核对新流程(是否补按了醒春潮、大招和声骸放没放、协奏确认等了多久)
        if self.compact_structure():
            waited = time.time() - self.con_full_at if self.con_full_at > 0 else 0
            # [team] run7(只加日志, 加在行尾, 前面的字段不变): ① 按大招前的协奏读数(con before liberation; n/a = 没读数;
            # late = 大招是协奏读满以后等冷却放的, 那时读数已经是满)。攒够几场以后看: 读数稳定在 0.83 以上的回合如果过场后都读满,
            # 才考虑把 CON_LIB_OVERSHOOT 从 0.88 往下调, 现在不动。② 离场前这一帧回路模板读到几段(forte at exit, 见 forte_tier_label):
            # 按技能文本回路没攒够的延奏备不出烟岚(受影响的是这一次还是下一次延奏、2 段算不算没攒够, 都未核实), 对照是之后两个绯雪回合
            # 帧上的枯霜重击数字(run6 的 S2 是 2 段离场, T2/T4 的重击都是 69822, T3 的数字被遮住)
            con_before = 'n/a'
            if self.turn_con_before >= 0:
                con_before = f'{self.turn_con_before:.2f}'
            elif self.turn_lib_late:
                con_before = 'late'
            self.logger.info(
                f'suisui turn [{self.TEAM_STRUCTURE}]: intro flag {self.has_intro}, drizzle rescue by E1 {self.turn_e1}, '
                f'liberation {self.turn_lib}, echo {self.turn_echo}, concerto full for {waited:.1f}s '
                f'(sure after liberation: {self.con_sure}), on field {self.time_elapsed_accounting_for_freeze(self.last_perform):.1f}s, '
                f'drizzle window {self.intro_window_elapsed():.1f}s from {"E1" if self.drizzle_start > 0 else "entry"}, '
                f'con before liberation {con_before} (overshoot line {self.CON_LIB_OVERSHOOT}), '
                f'forte at exit {self.forte_tier_label()}')
        self.switch_next_char()

    def compact_structure(self):
        """[team] run5: 结构开关是否为新流程(见 TEAM_STRUCTURE); 其它任何值都按 legacy 走。"""
        return self.TEAM_STRUCTURE == "compact"

    def perform_forte3_rotation(self):
        start = time.time()
        if self.should_heavy:
            if self.has_intro:
                self.heavy_attack(1.5)
            self.click_resonance()
            self.should_heavy = False
        # [team] 本次在场 E1 只尝试一次(留场后避免每轮循环都重复按 E); 云端回路3模板漏检的兜底标记
        e_tried = False
        forte3_fallback = False
        while self.time_elapsed_accounting_for_freeze(start) < self.FORTE_TIMEOUT:
            # [team] run5(compact): 以为是变奏入场, 但 E 位出现了醒春潮图标(suisui_e1): 她其实在浣尘时, 水云息刚攒满, 变奏没发生
            # (上一位的协奏读成满、实际差一点, 游戏没给延奏/变奏)。回路只在濯雨时里涨, legacy 在这里会一直普攻干等:
            # S3 16:04:39.2 起图标一直亮着(0.82-0.94 分), 普攻到 16:04:47.4 被一帧 0.60 分的"回路3"误报放行, 回合 13.1 塔秒、离场时回路是 0;
            # S6 16:07:11.0 起同样, 回合 15.2 塔秒。现在和无变奏流程一样: 按 E(醒春潮)进濯雨时 → 重击 → E, 再继续攒回路。
            # 放在回路判断之前: 这个状态下回路3 模板会有 0.46-0.64 分的误报。每回合只做一次; PC 也生效(图标只在浣尘时出现)
            # [team] run5 复核: 濯雨时是从这次醒春潮才开始的(S3 入场后 2.9s、S6 入场后 3.5s 图标才出现), 14/15s 窗口规则和
            # "等大招不超过窗口"的判断如果还从入场算, 这种回合会早 3-4s: 回路3 在手、协奏还差一点时, 过了入场 15s 只要回路3 有一帧
            # 没认出来就会不等协奏直接离场。所以记下按 E 之前的时刻, 图标确实消失(醒春潮放出去了)才把窗口改成从它算起;
            # 按了 2s 图标还在(没放出来)就仍按入场算, 不多站
            if self.compact_structure() and self.has_intro and not e_tried:
                e1_at = time.time()
                if self.try_e():
                    e_tried = True
                    self.turn_e1 = True
                    if not self.task.find_one(Labels.suisui_e1):
                        self.drizzle_start = e1_at
                    self.logger.info(
                        f'Suisui intro did not enter drizzle (E1 icon up at {self.time_elapsed_accounting_for_freeze(start):.1f}s '
                        f'after entry), cast E1 and build forte from here; drizzle window counted from E1: {self.drizzle_start > 0}')
                    self.rescue_heavy()
                    self.click_resonance()
                    continue
            # [team] run5(compact, 仅云端): 这里的"看到回路3"要过复核才算(见 forte3_confirmed 和 CLOUD_FORTE3_SURE)。
            # 真的回路3 稳定在 0.71-0.82 分; 误报是 0.54-0.64(S3 16:04:44.8-47.3 贴着 0.60 晃, S6 16:07:12.04 一帧 0.64)
            if self.forte3_available() and self.forte3_confirmed():
                self.logger.debug('forte3 available')
                break
            # [team] run5: 这里的回路3 也走同一个复核(legacy 下 forte3_confirmed 恒为 True, 与原来相同)
            elif self.forte2_available() or (self.forte3_available() and self.forte3_confirmed()):
                self.logger.debug('forte2 available')
                for i in range(7):
                    if self.forte3_available():
                        break
                    self.click(after_sleep=0.1)
                break
            # [team] 云端兜底(仅 is_browser): 协奏已满却长时间识别不到回路, 不再空等到 26s 超时, 直接进入大招/离场阶段
            if (self.task.is_browser()
                    and self.time_elapsed_accounting_for_freeze(start) > self.CLOUD_FORTE_FALLBACK_TIME
                    and self.is_con_full()):
                self.logger.warning('Suisui forte3 not detected on cloud but concerto is full, fallback')
                forte3_fallback = True
                break
            # [team] 无变奏入场的在场预算: 留场打法(e_tried)或云端下, 超过 NO_INTRO_FIELD_TIME_OUT 就不再等回路3(不要求协奏读满,
            # 协奏漏读时上面的云端兜底不生效), 直接进大招阶段; PC 上没放出 E1 的无变奏入场这段仍与内置一致
            if (not self.has_intro and (e_tried or self.task.is_browser())
                    and self.time_elapsed_accounting_for_freeze(start) > self.NO_INTRO_FIELD_TIME_OUT):
                self.logger.warning('Suisui no-intro field budget reached before forte3, fallback')
                forte3_fallback = True
                break
            # [team] 变奏入场满 INTRO_WINDOW_LEAVE 秒连回路2 都没见到: 濯雨时窗口马上结束, 不再攒回路(内置会等满 26s), 直接进大招/离场阶段
            if self.intro_window_elapsed() >= self.INTRO_WINDOW_LEAVE:
                self.logger.info(f'Suisui intro window {self.intro_window_elapsed():.1f}s without forte2/3, stop building forte')
                forte3_fallback = True
                break
            self.cycle_start()
            if not self.has_intro and not e_tried:
                if self.try_e():
                    # [team] 固定轴下穗穗离场必切绯雪; 内置"放完E1立刻切走"会让绯雪拿不到延奏增伤/烟岚,
                    # 故改为留场: E1 → 重击 → E(上游旧版留场打法), 然后继续攒回路3、放大招、攒满协奏再走
                    e_tried = True
                    self.heavy_attack(self.NO_INTRO_HEAVY_TIME)
                    self.click_resonance()
            self.click()
            self.cycle_sleep(self.ATTACK_INTERVAL)
        else:
            self.logger.warning('Suisui forte3 detection timed out')
            return

        liberation_clicked = False
        # [team] 协奏阶段时长: 无变奏入场(留场打法或云端)只用在场预算的剩余部分(至少 NO_INTRO_CON_MIN_TIME),
        # 协奏读不到满也会按时离场把场交给绯雪; 变奏入场以及 PC 上未放 E1 的无变奏入场仍是内置 12s
        concerto_timeout = self.CONCERTO_TIMEOUT
        if not self.has_intro and (e_tried or self.task.is_browser()):
            concerto_timeout = min(self.CONCERTO_TIMEOUT, max(
                self.NO_INTRO_CON_MIN_TIME,
                self.NO_INTRO_FIELD_TIME_OUT - self.time_elapsed_accounting_for_freeze(start)))
        # [team] 云端: 协奏阶段里(大招之后)是否见过回路2/3, 以及它开始消失的时刻; 用来识别"回路已被消耗"
        forte_seen = False
        forte_gone_since = 0
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < concerto_timeout:
            # [team] run4: 记着大招还在冷却时(liberation_cd_left > 0)不去按 R, 这一轮照常普攻。S2 16:03:57.76 读到冷却 2.9s,
            # 之后冷却数字连续识别不出来(读成 "A(22)" 之类), 通用判定当成可用, 16:03:58.3-16:04:00.0 对着冷却中的 R 连按了 25 次, 这 1.7s 没有普攻
            if not liberation_clicked and self.liberation_cd_left() <= 0:
                # [team] run5(compact, 仅云端): 记下按大招前的协奏读数, 见 CON_LIB_OVERSHOOT
                con_before_lib = self.get_current_con() if self.compact_structure() and self.task.is_browser() else 0
                liberation_clicked = self.click_liberation(wait_if_cd_ready=0)
                if liberation_clicked:
                    # [team] run5(compact): 大招前已有 0.85 以上, 加上大招的 +20 一定是真满
                    self.turn_lib = True
                    # [team] run7(只加日志): 云端 compact 才有这次读数(别的情况上面读成 0, 不记), 留给回合汇总
                    if self.compact_structure() and self.task.is_browser():
                        self.turn_con_before = con_before_lib
                    if con_before_lib >= self.CON_LIB_OVERSHOOT:
                        self.con_sure = True
                    # [team] run4: 放出后清掉记录, 新的 25s 冷却由之后读到的数字重新记
                    self.lib_ready_at = 0
                    # [team] 大招过场后界面是淡入的(run3 S4: 过场结束 0.2s 时回路2 只有 0.43 分), 所以大招前看到的回路不算数, 重新记
                    forte_seen = False
                    forte_gone_since = 0
                    self.task.next_frame()
                    continue
            # [team] 云端(仅 is_browser): 大招后见过回路2/3, 之后连续 CLOUD_FORTE_GONE_TIME 秒两个模板都不在, 说明回路已被消耗、
            # 等不来回路3了(run3 S4: 04:52:38 回路2 被消耗, 之后白等 4s 兜底到 04:52:40.6 才走)。PC 不跟踪, forte_consumed 恒为 False
            # [team] run5(compact): 回路3 已到、协奏还没读满: 这段本来就是纯普攻补协奏, 插一次声骸(只按一下, 每回合一次)。
            # 回路3 没到之前不放(普攻在攒回路), 协奏已满也不放(该走了)。见 USE_ECHO
            if (self.compact_structure() and self.USE_ECHO and not self.turn_echo and self.forte3_available()
                    and not self.concerto_full() and self.echo_available()):
                self.turn_echo = bool(self.click_echo(time_out=0))
            forte_consumed = False
            if self.task.is_browser():
                if self.forte3_available() or self.forte2_available():
                    forte_seen = True
                    forte_gone_since = 0
                elif forte_seen:
                    if forte_gone_since == 0:
                        forte_gone_since = time.time()
                    forte_consumed = time.time() - forte_gone_since >= self.CLOUD_FORTE_GONE_TIME
            # [team] 濯雨时窗口快结束还没到回路3(见 INTRO_WINDOW_LEAVE 的说明): 协奏已满立刻离场, 否则最多打到 INTRO_WINDOW_END 秒就离场。
            # 回路3 已经在的时候不走这里, 仍由下面"协奏满 + 回路3"的条件离场; 和上面"回路已被消耗"的规则不冲突: 那条管清空之后
            # (以及无变奏入场), 这条在清空之前就走了
            if not self.forte3_available():
                window = self.intro_window_elapsed()
                # [team] run5: 协奏条件改用 concerto_ready()(compact 云端多一段确认; legacy 与原来的 concerto_full() 完全相同);
                # 15s 那条不看协奏, 确认没等完也照走
                if window >= self.INTRO_WINDOW_END or (window >= self.INTRO_WINDOW_LEAVE and self.concerto_ready()):
                    self.logger.info(f'Suisui intro window {window:.1f}s without forte3, leave (concerto full: {self.concerto_full()})')
                    # [team] run4: 这条出口不等大招冷却: 窗口已经到点, 再等回路就被清空了
                    return
            # [team] 云端兜底(仅 is_browser): 协奏已满而回路3模板漏检时, 走兜底标记或补 CLOUD_FORTE3_GRACE 秒后离场; 回路已被消耗时
            # 不再等这 4s, 立即离场。协奏判定改用 concerto_full()(云端读到过满环即保持)。PC 条件与内置一致
            # (与内置相同, 出口不要求大招已放出: 大招在 CD/能量不足时会不放大招直接离场)
            # [team] run5: 同上, concerto_full() → concerto_ready()。run5 复核: 大招还没放时带上 lib_pending, 见 concerto_ready
            if self.concerto_ready(lib_pending=not liberation_clicked) and (self.forte3_available() or forte3_fallback or (
                    self.task.is_browser()
                    and (forte_consumed
                         or self.time_elapsed_accounting_for_freeze(start) > self.CLOUD_FORTE3_GRACE))):
                # [team] run4: 该离场了而大招只差一点冷却: 等它转好放掉再走(有上限, 不超过濯雨时窗口; 见 wait_and_cast_liberation)
                if not liberation_clicked:
                    cast = self.wait_and_cast_liberation()
                    # [team] run5 复核(仅 compact 云端; legacy、PC 不进这个分支, 照旧直接离场): 等到并放出了大招, +20 协奏必满,
                    # 不用再确认; 没放出而协奏确认还没等完, 回到循环继续普攻把确认等完再走(每回合只回来一次)
                    if self.compact_structure() and self.task.is_browser():
                        if cast:
                            self.con_sure = True
                        elif not self.lib_wait_done and not self.concerto_ready():
                            self.lib_wait_done = True
                            continue
                return
            self.click(after_sleep=0.1)
        # [team] 日志带上濯雨时窗口已过多久(不是变奏入场时为 -1): 回路3 在、协奏读不满时上面的窗口规则不生效, 靠这条核对是不是拖到了回路清空之后
        self.logger.warning(f'Suisui concerto fill timed out (intro window {self.intro_window_elapsed():.1f}s)')

    def try_e(self):
        if self.task.find_one(Labels.suisui_e1):
            start = time.time()
            while self.task.find_one(Labels.suisui_e1) and self.time_elapsed_accounting_for_freeze(start) < 2:
                self.send_resonance_key()
                self.sleep(0.05)
            return True

    def liberation_cd_left(self):
        """[team] run4: 大招冷却还剩多少秒(估计值), 0 表示没有在冷却。PC 也生效。

        读到的冷却数字(框架的 get_cd 大于 0.2)折算成转好时刻记下来; 读不到数字时, 用记下的转好时刻倒推。
        云端冷却数字时常识别不出来(S2 里 2.9s 之后的十几帧读成 "A(22)"、"此A(15)" 等), 框架只把上一次读数保持一帧,
        之后就当成没有冷却; 这里把读到过的数字一直记到它转好为止, 记着冷却的时候不去按 R。
        按墙钟倒推, 中间有时停时游戏里的冷却会比估计的晚一点转好, 那一小段由内置 click_liberation 自己的可用判定兜住。
        run4 复核: 单次读数不直接当记录。S2 那串读数里就有一次误读(3.4 → 1.1 → 2.9, 0.5s 之内): 读低了只是早按 R, 读高了
        (比如多认出一位数字)而后面又刚好识别不出来, 就会一直记着一个不存在的冷却、整轮不放大招。现在:
        - 和现有记录对得上(转好时刻相差不超过 LIB_CD_AGREE 秒)的读数: 用它更新记录;
        - 对不上、或者还没有记录: 先当候选, 连续 LIB_CD_READS 次读数彼此对得上才记成(或改成)记录, 单独一次跳变不改记录;
        - 这一帧读到了数字但还没有记录: 返回这次读数(这一帧通用判定本来也不会当成可用), 不留到后面的帧。
        冷却数字正常时每 0.25-0.3s 就有一次读数, 记录在进入协奏阶段后约 0.6s 建立。
        """
        cd = self.task.get_cd('liberation')
        now = time.time()
        if cd > 0.2:
            ready = now + cd
            # [team] run4 复核: 原来是读到就直接记; 现在与记录对得上才更新记录, 对不上的先当候选
            if self.lib_ready_at > now and abs(ready - self.lib_ready_at) <= self.LIB_CD_AGREE:
                self.lib_ready_at = ready
                self.lib_cd_reads = 0
            elif now - self.lib_cd_read_time > 0.05:
                # [team] run4 复核: 候选连续 LIB_CD_READS 次对得上才记成记录; 同一帧里的第二次调用(间隔不到 0.05s)不重复计数
                agree = self.lib_cd_reads > 0 and abs(ready - self.lib_cd_cand) <= self.LIB_CD_AGREE
                self.lib_cd_reads = self.lib_cd_reads + 1 if agree else 1
                self.lib_cd_cand = ready
                self.lib_cd_read_time = now
                if self.lib_cd_reads >= self.LIB_CD_READS:
                    self.lib_ready_at = ready
                    self.lib_cd_reads = 0
        # [team] run4 复核: 有记录按记录倒推; 没有记录时只认这一帧的读数
        if self.lib_ready_at > now:
            return self.lib_ready_at - now
        return cd if cd > 0.2 else 0.0

    def wait_and_cast_liberation(self):
        """[team] run4: 协奏和回路都够、该离场时调用: 大招冷却只剩不超过 LIBERATION_WAIT_MAX 秒就边普攻边等它转好, 放掉再离场。

        不等的情况: 没有冷却记录(大招放不出是因为能量不够, 等不来); 冷却剩得更久; 变奏入场时等完会超过 INTRO_WINDOW_LEAVE
        (濯雨时窗口, 回路到点清空, 赶不上延奏)。等待上限是剩余冷却 + LIBERATION_WAIT_EXTRA 秒, 大招只按一轮, 没放出也离场。
        S2: 16:04:00.1 该离场, 冷却记录还剩约 0.6s(16:03:57.76 读到 2.9s), 窗口 10.7s → 等到 16:04:00.7 放大招;
        S4: 16:05:32.1 该离场, 还剩约 0.6s, 窗口 8.0s → 同样等到转好放掉。
        """
        left = self.liberation_cd_left()
        if left <= 0 or left > self.LIBERATION_WAIT_MAX:
            return False
        window = self.intro_window_elapsed()
        if window >= 0 and window + left > self.INTRO_WINDOW_LEAVE:
            return False
        self.logger.info(f'Suisui liberation ready in {left:.1f}s, keep attacking and cast it before leaving')
        deadline = time.time() + left + self.LIBERATION_WAIT_EXTRA
        while time.time() < deadline:
            if self.liberation_cd_left() <= 0 and self.liberation_available():
                if self.click_liberation(wait_if_cd_ready=0):
                    self.lib_ready_at = 0
                    # [team] run5: 记进回合汇总日志(不影响流程)
                    self.turn_lib = True
                    # [team] run7(只加日志): 这次大招是协奏读满以后放的, 汇总里写 late
                    self.turn_lib_late = True
                    return True
                break
            self.click(after_sleep=0.1)
        self.logger.info('Suisui liberation did not come up in time, leave without it')
        return False

    def intro_window_elapsed(self):
        """[team] 本次变奏入场后过了多久(秒, 从 last_perform 起, 已扣大招过场等冻结); 不是变奏入场时返回 -1(没有濯雨时窗口)。

        run5 复核(compact): 这一回合是补按醒春潮才进的濯雨时(drizzle_start > 0)就从那次按键算起, 其余情况和 legacy 不变。
        """
        if not self.has_intro:
            return -1
        if self.compact_structure() and self.drizzle_start > 0:
            return self.time_elapsed_accounting_for_freeze(self.drizzle_start)
        return self.time_elapsed_accounting_for_freeze(self.last_perform)

    def concerto_full(self):
        """[team] 协奏阶段的"协奏已满"判定: PC 与内置一致(is_con_full 单帧读数)。

        云端满环的读数在 0.86-1.0 之间抖动(run3 S4 回放: 回路被消耗后的 5 帧里只有 1 帧读到 1, 实际离场比 4s 兜底到点又晚了 0.6s)。
        协奏在场上不会下降, 所以云端改用 BaseChar.get_current_con(): 本次在场读到过一次满环就保持为满,
        切人时框架读的是同一个值, 变奏标记也不会因为切人那一帧读低而丢掉。
        """
        if self.task.is_browser():
            return self.get_current_con() == 1
        return self.is_con_full()

    def concerto_ready(self, lib_pending=False):
        """[team] run5: 离场用的"协奏已满"。legacy、PC: 就是 concerto_full()(lib_pending 不起作用)。

        compact + 云端: 第一次读满后继续普攻 CON_CONFIRM_TIME 秒才返回 True(调用方的循环本来就在普攻)。原因见 CON_CONFIRM_TIME:
        云端读数在环还差约 3% 时就报满, 这时切人游戏不给延奏 —— 没有 +25% 增伤, 没有烟岚, 绯雪也没有变奏, 攒好的回路还留在场下作废。
        不用等的情况: 这一轮大招是在协奏 0.85 以上时放的(con_sure)。带着上一轮没用掉的满协奏进场时, 进协奏阶段已过了五六秒普攻,
        多等的这 0.8s 也只是照常普攻。等待期间协奏读数是保持为满的(get_current_con 读到过 1 就不再重读), 所以只看时间。
        run5 复核: lib_pending=True(调用方这一轮还没放大招)而大招冷却只剩 LIBERATION_WAIT_MAX 秒以内时, 不在这里等确认, 直接返回 True,
        让调用方和 legacy 一样马上进 wait_and_cast_liberation: 大招放出就必满, 确认是多余的; 而且先等 0.8s 确认会把"估计的转好时刻之后
        再等 LIBERATION_WAIT_EXTRA 秒"的余量吃掉(S2/S4 离场时冷却还剩 0.6-0.8s, 确认等完时记录刚好显示转好, 再进去就不等了)。
        大招没等到时调用方会回来把确认等完(lib_wait_done, 每回合一次)。
        """
        if not self.concerto_full():
            return False
        if not self.compact_structure() or not self.task.is_browser() or self.con_sure:
            return True
        if self.con_full_at == 0:
            self.con_full_at = time.time()
            self.logger.debug(f'Suisui concerto reads full, keep attacking {self.CON_CONFIRM_TIME}s to be sure')
        if lib_pending and not self.lib_wait_done and 0 < self.liberation_cd_left() <= self.LIBERATION_WAIT_MAX:
            return True
        return time.time() - self.con_full_at >= self.CON_CONFIRM_TIME

    def rescue_heavy(self):
        """[team] run5(compact): 补按醒春潮之后的那次重击。动作和日志与内置 heavy_attack(NO_INTRO_HEAVY_TIME) 相同,
        只是把松开鼠标放进 finally: 内置写法在 sleep 里遇到战斗结束时不会松开左键(无变奏流程里原有的那次重击也是这样, 没有去动它)。
        """
        self.check_combat()
        self.logger.debug('heavy attack start')
        self.task.mouse_down()
        try:
            self.sleep(self.NO_INTRO_HEAVY_TIME)
        finally:
            self.task.mouse_up()
        self.sleep(0.01)
        self.logger.debug('heavy attack end')

    def forte3_confirmed(self):
        """[team] run5: 攒回路阶段对"回路3 出现"的复核。legacy、PC: 恒为 True(单帧即算, 与原来相同)。

        compact + 云端(run5 复核后): 最多 FORTE3_CONFIRM_TIME 秒, 每普攻一下(约 0.1s)看一次: 有一次低于云端阈值 0.60 就不算;
        有一次不低于 CLOUD_FORTE3_SURE(0.68) 就算; 到点都在 0.60-0.68 之间也不算(回到攒回路的循环, 下一轮再看)。
        真的回路3 第一次复核就过(0.71 以上), 多花约 0.1s 而且这 0.1s 在普攻。复核没过也不会卡住: 真的回路3 出现时回路2
        一定也在(0.70-0.86), 调用处回路2 那条分支照样放行; 再不行还有 14s 窗口规则。
        """
        if not self.compact_structure() or not self.task.is_browser():
            return True
        start = time.time()
        while time.time() - start < self.FORTE3_CONFIRM_TIME:
            self.click(after_sleep=0.1)
            if not self.forte3_available():
                return False
            if self.task.find_one(Labels.suisui_forte3, threshold=self.CLOUD_FORTE3_SURE):
                return True
        return False

    def forte_tier_label(self):
        """[team] run7(只加日志): 当前这一帧回路模板读到几段: 3 或 2; 两个模板都没读到写 0(只有 1 段也是 0, 没有 1 段的模板)。

        只在回合汇总里调用一次(离场前), 不等待。多数回合用的是协奏阶段最后一轮循环的同一帧; 最后一步是普攻或补放大招的回合那一帧已经
        作废, 这里取的新帧就是紧接着切人(switch_next_char 一开头)本来要取的那一帧, 不多截图。读数和流程里用的是同一套模板和阈值,
        所以云端有同样的误差: 只有回路2 时回路3 模板是 0.43-0.50 分(阈值 0.60), 浣尘时水云息满时回路3 会有 0.54-0.64 的误报。
        汇总里 con before liberation 写 late 的回合, 这次读数紧跟在大招过场之后, 界面还在淡入(run3 S4: 过场结束 0.2s 时回路2
        只有 0.43 分), 可能读低, 以帧为准。
        """
        if self.forte3_available():
            return 3
        return 2 if self.forte2_available() else 0

    def forte_threshold(self):
        # [team] 回路模板阈值: 仅云端(is_browser)放宽, PC 保持内置 0.75
        return self.CLOUD_FORTE_THRESHOLD if self.task.is_browser() else 0.75

    def forte3_available(self):
        # [team] 阈值改为按环境取值(PC 仍为 0.75)
        return bool(self.task.find_one(Labels.suisui_forte3, threshold=self.forte_threshold()))

    def forte2_available(self):
        # [team] 阈值改为按环境取值(PC 仍为 0.75)
        return bool(self.task.find_one(Labels.suisui_forte2, threshold=self.forte_threshold()))

    def switch_out(self, con_full=False):
        super().switch_out(con_full=con_full)
        if con_full:
            self.last_forte3_switch = time.time()

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        since_last = self.time_elapsed_accounting_for_freeze(self.last_forte3_switch)
        # [team] 固定轴 千咲→穗穗→绯雪→千咲 的选人钉死; 仅在内置回路3锁定期(16s)之外生效, 锁定期内仍走下面内置的 NO
        if current_char and since_last >= self.FORTE3_SWITCH_LOCKOUT:
            # [team] 绯雪离场先去千咲铺垫, 穗穗只作兜底; 用 LOW 而非 NO, 千咲被治疗锁定时仍可切来, 不会出现全员 NO
            if current_char.char_name == 'char_hiyuki':
                return SwitchPriority.LOW
            # [team] 千咲离场一律切穗穗, 不让通用选人器把千咲延奏直接给绯雪而跳过穗穗的延奏增伤
            if current_char.char_name == 'char_chisa':
                return SwitchPriority.MUST
        if since_last > 40:
            return SwitchPriority.MUST
        elif since_last < self.FORTE3_SWITCH_LOCKOUT:
            return SwitchPriority.NO
        has_main_dps = any(
            char and char != self and char.is_main_dps
            for char in getattr(self.task, 'chars', [])
        )
        if has_main_dps:
            if current_char and current_char.is_main_dps and has_intro:
                return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)
