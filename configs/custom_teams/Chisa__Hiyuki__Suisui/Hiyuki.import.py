import time
from src.char.BaseChar import BaseChar, SwitchPriority

class Hiyuki(BaseChar):
    # 在场/阶段总超时 (秒)
    FIELD_TIME_OUT: float = 16.0
    # Linnai BUFF 时长 (秒)
    LINNAI_FIELD_TIME_OUT: float = 18.0
    # hold_liberation 长按的总超时 (秒)
    # [team] run7: 这个上限不要调短, 长按也不要改成点按。技能文本(BWiki 绯雪页): 长按 lib2 "每隔一定时间消耗1点【锻雪·归刃】...
    # 归零后, 会自动施放", 每点 +795.24%; 点按在不满 3 点时一点都不消耗。run6 帧: T1 带 2 层(232901_358 图标写着"2"), 长按里
    # 232903_004 掉到 1 层、232904_033 归零后放出, lib2 是 62757+251025; T2-T4 是 1 层, 50677+202708。层数越多按得越久(见 log_blade_turn)
    HOLD_LIB_TIME_OUT: float = 8.0
    # lib1 CD ≤ 此值 (秒) 才进 perform_standard
    STANDARD_LIB_CD_MAX: float = 3.5
    # 入场起手普攻时长 (秒)
    INTRO_NORMAL_ATTACK_TIME: float = 1.0
    # 共鸣后接的普攻时长 (秒)
    POST_RES_NORMAL_ATTACK_TIME: float = 0.3
    # 放完大招后、切人前的 settle (秒)
    POST_LIB_SETTLE: float = 0.5
    # [team] 删掉了内置的 LIB2_KENDO_COUNT(回路重击计数达到 N 次才放 lib2)和对应的计数分支。0 链的机制: 见心(lib1)只给 3 点武霜,
    # 每次消耗武霜的居合给 1 层淬寒, 满 3 层后重击变成枯霜重击(616%), 打出后得 1 层归刃, 长按 lib2 每层归刃 +795%。所以每轮只有
    # 1 次枯霜重击, 目标就是"打出这 1 次、确认打出后再长按 lib2"; 第 2、3 次重击等不来, 计数永远到不了 3。
    # run3 云端实测 4 轮里 3 轮没打出: 提示出现后 0.19-0.37s 就开始长按 R(T1/T4, 重击只按了 0.03/0.07s), 或把重击按在 F 击破的过场里
    # (T2, 0.69s)。只有 T3 按住 0.95s 打出了(伤害 69822), 那一轮 lib2 末段 202708, 没打出的两轮是 112615 和 88496
    # [team] run4 更正: run3 T3 重击命中时 R 外圈由蓝变紫, 当时被理解成"得到归刃层数"。run4 的录像说明紫色满圈只表示 R 能量已满
    # (lib2 可放), 和层数无关, 见 lib_ring_color 的说明; 所以外圈颜色现在只用来判断"R 能不能放", 不再用来确认重击
    # [team] 枯霜重击: 鼠标至少按住的时长(秒), 这之前不看任何"已打出"信号也不松手。T3 按住 0.95s 打出; 录像里技能 CD 数字在按下后
    # 约 0.65s 停走(重击自带时停, 说明这时已经起手), 留出云端输入延迟取 1.0s
    FORTE_HEAVY_MIN_HOLD: float = 1.0
    # [team] 枯霜重击: 鼠标最长按住的时长(秒), 到点松手后继续等确认。取在 T3 的 0.95s 和内置 heavy_click_forte 的 2s 上限之间
    FORTE_HEAVY_MAX_HOLD: float = 1.5
    # [team] 枯霜重击: 从按下鼠标起等"已打出"确认的最长时间(秒)。T3 从按下到命中(提示消失、普攻图标变回普通刀、R 外圈变紫)是 2.7-2.9s
    FORTE_HEAVY_CONFIRM_TIME_OUT: float = 3.6
    # [team] 枯霜重击从按下到确认通常要的时间(秒), 只用来判断"现在开始还来不来得及"
    FORTE_HEAVY_NEED: float = 3.0
    # [team] 枯霜重击最多按几次: 第 1 次没确认而且提示还在(确实没打出, 比如被打断或按在过场里)才会再按 1 次
    FORTE_HEAVY_MAX_TRIES: int = 2
    # [team] 兜底: 提示第一次出现后超过此时长(秒)仍没确认打出, 就不再等, R 能用就直接长按 lib2。原先估计 2s 就够, 但实测从按下
    # 到能确认要 2.7-2.9s(2s 时重击还在动画里), 所以取"两次尝试 + 余量"
    FORTE_HEAVY_GIVE_UP: float = 8.0
    # [team] 兜底: 进入大招态(lib1 结束)后超过此时长(秒, 已扣冻结)还没出现过枯霜提示, R 能用就直接长按 lib2。run3 里提示出现在
    # 进入大招态后 9.3-12.0s
    NO_PROMPT_LIB2_TIME: float = 14.0
    # [team] 枯霜重击已确认打出、但本阶段预算用完时 R 还没亮(能量差一点): 还在大招态就边普攻边再等最多这么久(秒)。run3 里 R 最晚在
    # 提示出现后 1.5s 亮起, 都早于重击确认(提示后约 3s), 正常用不到
    CONFIRMED_LIB2_WAIT: float = 3.0
    # [team] 云端判断"枯霜提示已消失"用的阈值, 仅 is_browser() 生效(PC 仍是内置 0.7)。run3 回放(框架原函数打分): 提示在时 0.66-0.82
    # (淡入和按住鼠标时 0.66-0.76; 实时画面里 5 次长按全部因为单帧跌破 0.7 被提前松手), 提示不在时最高 0.45
    CLOUD_FORTE_GONE_THRESHOLD: float = 0.55
    # [team] 云端: 提示分数落在 0.55-0.7 之间(没到识别阈值, 也没低到能算消失)时, 不按任何键复核的最长时间(秒), 仅 is_browser() 生效。
    # run3 回放里提示刚出现的那一帧是 0.657 / 0.663(图标淡入, 画面上已经看得到提示), 下一帧(约 0.5s 后)是 0.75-0.82
    CLOUD_FORTE_UNSURE_WAIT: float = 0.5
    # [team] R 图标外圈颜色的判定线(占"box_liberation 放大后的外圈框"面积的比例)。run3 大招态 128 帧(框架原函数): 蓝圈 101 帧蓝色占 0.049-0.494(最低的几帧是能量没满、
    # 外圈只亮一段), 紫圈 27 帧蓝色最多 0.009、紫色占 0.096-0.305(蓝圈时背景闪光也能让紫色到 0.30, 所以判紫圈必须同时要求蓝色消失)。
    # [team] run4 用同一套范围按录像帧复算(纯 cv2): T5 进场到长按 33 帧全部判紫(蓝 ≤0.015, 紫 0.159-0.335); T7 进场到长按 29 帧里
    # 24 帧判紫, 5 帧被背景特效盖住(4 帧认不出、1 帧误判成蓝); T4 假长按的 8s 里 16 帧全部判蓝(蓝 0.089-0.107), 图标框里没有白色;
    # 真放出的 3 次蓄力(T2/T3/T7)15 帧里 14 帧判紫、图标框里都有白色
    LIB_RING_BLUE_MIN: float = 0.03
    LIB_RING_BLUE_GONE: float = 0.02
    LIB_RING_PURPLE_MIN: float = 0.08
    # [team] R 图标外圈两种颜色的范围(lib_ring_color 用)。取自 run3 云端录像外圈像素的 5%-95% 分位: 蓝圈 B 156-255 / G 114-236 / R 62-160,
    # 紫圈 B 154-253 / G 73-152 / R 75-199; 两个范围在 G、R 上错开, 互不重叠
    LIB_RING_BLUE_COLOR = {'r': (55, 135), 'g': (150, 240), 'b': (190, 255)}
    LIB_RING_PURPLE_COLOR = {'r': (100, 205), 'g': (65, 135), 'b': (150, 255)}
    # lib2 CD 等待时间 (秒)
    HOLD_LIB_CD_WAIT: float = 1.5
    # [team] run4, 仅 is_browser() 生效: 长按 lib2 满此时长(秒)队伍界面还在(没进过场)、而且 R 这段时间看起来一直不可放,
    # 就松手当作没放出, 回去继续打。
    # 录像里真放出的 4 次从按下到界面消失是 1.9-3.2s(T3 1.9-2.5, T7 2.0-2.5, T2 2.7-3.2; T5 3.2-3.8, 其中前 2.2s R 被 E 的
    # 动作压暗): 蓄力阶段是时停, 界面还在, R 图标保持白色、外圈保持紫色。所以到点不是一律松手, 而是"到点且最近
    # LIB2_HOLD_READY_GAP 秒内都没见过 R 可放"才松手: T4 那次(外圈一直是蓝的、图标是暗的)会到点松手, 真在蓄力的不会被掐断。
    # 总上限仍是内置的 HOLD_LIB_TIME_OUT
    # [team] run4 复核: 由 2.5s 改为 3.0s。T5 那次(16:06:51.39 按下)R 被 E 的动作压暗, 录像里按下后 +0.1/+0.65s 图标框没有白色,
    # +1.2s 有, +1.7s 又没有, +2.2s 起才稳定有: 2.5s 时"最近 1s 见过 R 可放"只靠 +2.2s 那一帧, 压暗再长 0.3s 就会把真在蓄力的
    # lib2 掐掉。3.0s 时要求的是 2.0-3.0s 之间见过, 余量约 0.8s; T4 假长按的 8s 里 16 帧全是蓝圈, 晚 0.5s 检查照样松手(多站 0.5s)
    LIB2_HOLD_CHECK_TIME: float = 3.0
    LIB2_HOLD_READY_GAP: float = 1.0
    # [team] run4: 一个回合里长按 lib2 被判"没放出"的次数上限, 到了本回合就不再长按(下一回合重新计), 防止反复站桩
    # [team] run4 复核: 这个 2 次只用于云端(一次最多站 3s)。PC 的长按循环还是内置条件, 没放出时会按满 8s, 所以 PC 一个回合只算 1 次
    # (见 lib2_ready), 最坏和内置一样站 8s, 不会变成 2×8s
    LIB2_HOLD_MAX_ABORTS: int = 2
    # [team] run4 复核: 枯霜重击刚确认打出(提示消失)时, 至少等到确认后这么久(秒)再下"R 没满"的结论, 即使阶段预算或穗穗期限已经到了。
    # 提示消失和外圈变紫不保证落在同一帧(T3: 录像 160512_878 还是蓝圈, 160513_365 已是紫圈, 重击在 16:05:13.29 确认);
    # 只读一帧读到蓝圈, 就会把其实已经能放的 lib2 记成"待放"拖到下一回合
    LIB2_RING_SETTLE: float = 0.6
    # [team] run4, 仅 is_browser() 生效: R 外圈颜色认不出(既不是蓝也不是紫)时, 通用判定连续可用满此时长(秒)才当作 lib2 可放。
    # 录像里认不出的帧都是单帧(T7 29 帧里 4 帧, 约 0.5s), 到不了这个时长; 这条只防"颜色范围整体对不上、紫圈永远读不出"时 lib2 再也放不出来
    LIB2_UNKNOWN_RING_WAIT: float = 2.5
    # [team] run4: 过场至少持续这么久(秒)才算真的进过过场; 更短的"队伍界面不见了"按单帧漏检处理。lib1 过场 2.5-3s, lib2 5.6s
    LIB_CUTSCENE_MIN: float = 0.5
    # [team] run4: 按下 lib1 后, 从按键起最多等这么久(秒)看队伍界面有没有消失(进过场)。内置 click_liberation 只等 0.4s;
    # T1 16:03:32.22 按下, 界面在 0.56-1.12s 后才消失, 被判成"没放出"后直接切人切进了自己的过场。PC 也生效(只在内置已判失败后多等)
    LIB1_CONFIRM_TIME: float = 1.5
    # [team] run4: 判断常态/大招态时队伍界面不在(过场里), 最多等这么久(秒)让界面回来再判断, 不直接切人。PC 也生效
    LIB_HUD_WAIT: float = 7.0
    # [team] run4: "lib2 待放"标记的有效期(秒, 墙钟)。实测标记立起到下次进场是 14s 和 33s; 大招态本身跨回合保持了至少 69s
    # (T4 16:05:42 进入, T5 16:06:51 才放 lib2)。过期只是回到"不知道"的状态, 按原来等提示的流程走
    LIB2_PENDING_EXPIRE: float = 90.0
    # [team] run4: 回合开头放掉待放的 lib2 之后, 同一回合接着打常态→lib1 时, 常态阶段的上限(秒, 从 lib2 过场结束算, 已扣冻结)。
    # 录像 16:07:01-05(T5 的 lib2 之后): R 上没有冷却数字(lib1 的 25s 冷却从上一次 lib1 起算: T3 16:04:57.6 放出, 冷却在 16:05:38.1
    # 转完, 塔计时正好走了 25.0s; 待放的回合里上一次 lib1 早就过了 25s), 但图标是暗的、回路条是空的, 要重新攒满回路打出重击 lib1
    # 才亮(和每次常态进场一样; 变奏进场自带两格, T3/T6 用了 4.2/5.8s, 从空条开始估计 7-9s, 这个数需要游戏内确认)。
    # 超时没放出 lib1 就离场
    RESUME_STANDARD_TIME_OUT: float = 12.0
    # [team] run4 复核: 回合开头放过待放 lib2 的那种回合, 整个回合共用一个在场预算(秒, 从入场 last_perform 计, 已扣大招冻结):
    # 接着打的常态、lib1 之后新的大招态、出循环后等 R 都只能用它的剩余部分, 到点就离场。原来几段各有各的上限(待放阶段约 17s、
    # 常态 12s 外加重击后等 R 的 12s、大招态 16s 外加重击 3.6s 和出循环后的 3s), 回放里这种回合在场 40.1s, 按上限相加最坏约 60s,
    # 而 run4 最长的一个绯雪回合是 30.9s; 那么久穗穗的延奏增伤早过期了, 千咲(奶)也一直上不了场。
    # 22s 的来历: 入场普攻约 1.2s + 常态估计 7-9s + 大招态里提示出现 9.1-10.3s, 即入场 17.5-20.5s 时开始按重击(已经按下的重击照常
    # 打完并确认, 约 3s, 只有这一小段可以超出预算); 加上两段过场(lib2 约 8s、lib1 约 4s)墙钟约 33-36s。常态攒回路要多久是估计值,
    # 需要游戏内确认; 攒得慢、预算到了还没轮到重击也不亏: 大招态跨回合保留, 下次进场接着等提示(T1→T2 就是这样)
    RESUME_TURN_TIME_OUT: float = 22.0
    # [team] run4 复核: 待放的 lib2 在入场后这么久(秒, 已扣冻结)之内放出, 才在同一回合接常态→lib1; 放得更晚(进场时 R 还没满, 在大招态里
    # 等了一阵才满)就和以前一样放完离场。入场 8s 之后剩下的预算不够"常态 7-9s 再加几次居合"
    RESUME_ENTRY_MAX: float = 8.0
    # [team] run4 复核: 上面那种回合里, 常态打出回路重击后等 R 亮起至少给这么久(秒), 其余按常态阶段剩下的时间给
    # (T1/T6 从回路提示出现到按下 lib1 约 2.3s, 其中一部分是重击本身)
    RESUME_LIB_WAIT_MIN: float = 1.0
    # 重击/大招前等"重新锁定敌人(has_long_action2)"的最长等待 (秒): 超时仍未锁上则跳过本次, 不空招
    WAIT_LOCK_TIME_OUT: float = 2.0
    # [team] 穗穗延奏(烟岚ATK+延奏增伤)入场时的在场总预算(秒, 从入场 last_perform 计, 已扣大招冻结): 常态阶段与大招态共用这 18s,
    # 而不是像琳奈路径那样两段各 18s 相加(36s 会让穗穗 30s 延奏增伤中途过期, 也打乱千咲/穗穗的锁定节奏)
    SUISUI_FIELD_TIME_OUT: float = 18.0
    # [team] 穗穗延奏入场时大招态至少保留的时长(秒): 常态阶段把预算用完时仍留出约 2 次居合+超时兜底 lib2 的时间, 避免 lib1 后 0 居合就交 lib2
    SUISUI_LIB_MIN_TIME: float = 8.0
    # [team] 穗穗延奏入场时 lib1 CD 的放宽上限(秒): CD 略大于 3.5s 时留场攒能等大招, 而不是 1s 后空切浪费增伤
    SUISUI_STANDARD_LIB_CD_MAX: float = 6.0
    # [team] 穗穗延奏入场时, lib2 最晚在入场后多少秒(墙钟, 从 last_perform 起)开始长按: 穗穗延奏增伤只有 30s。这条线只限制新加的
    # 等待: 枯霜重击要在 SUISUI_LIB2_DEADLINE - FORTE_HEAVY_NEED 之前开始才按, 来不及就不等重击直接放 lib2; 原有的在场预算不变。
    # 这是按正常耗时算的(锁定在、确认约 3s); 卡着这条线开始、又把等锁定 2s 和等确认 3.6s 都用满的最坏情况, lib2 在入场约 29s 才开始长按
    SUISUI_LIB2_DEADLINE: float = 26.0
    # [team] 云端(浏览器/WebRTC)锁定图标单帧漏检时的复核时长(秒), 仅 is_browser() 生效
    CLOUD_RECHECK_TIME: float = 0.4
    # [team] 云端长按 lib2 松键后等队伍界面回来的最长时间(秒), 仅 is_browser() 生效, PC 仍是内置 3s。run3 里过场从松键算起
    # 5.6-5.7s(4/4), 内置只等 3s 就去切人, 切人键有约 2s 全按进过场里(36 条 not in team while switching);
    # 切人循环里看不到队伍界面超过 5s(野外刷声骸是 3s)会被判成脱战, 所以不只是日志难看
    CLOUD_LIB2_TEAM_WAIT: float = 7.0
    # [team] 云端 hiyuki_right(右键位的特殊图标)阈值, 仅 is_browser() 生效, PC 仍是内置 0.5。run3 回放(绯雪在场 175 帧): 特殊图标
    # 不在时最高 0.462(平时的冲刺图标集中在 0.40-0.46), 特殊图标 0.88-0.94, 切换动画的 5 帧 0.65-0.88;
    # 0.5 离冲刺图标的分数只有 0.04, 误判就会白按一次右键(闪避)
    CLOUD_RIGHT_THRESHOLD: float = 0.65

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lib_permission = True
        # [team] 内置的 lib2_count(回路重击计数)已删除, 换成下面这组"本轮大招态"的记录, 由 reset_blade_turn() 统一清零
        self.reset_blade_turn()
        # [team] 最近一次长按 lib2 松开 R 的时刻, 供 post_lib_settle 在云端计算还要不要再等
        self.lib2_release_time = 0
        # [team] run4: 跨回合保留的"lib2 待放"标记和它立起的时刻。枯霜重击已经打出(或这一步已经放弃)、但离场前 lib2 没放出时立起,
        # 不在 switch_out 里清; lib2 放出、回到常态、战斗重置或过期时清
        self.lib2_pending = False
        self.lib2_pending_at = 0
        # [team] run4: 同一次大招态里, 之前几个回合已经在场打过的时长(秒, 已扣冻结), 给"等不到提示"的兜底计时用
        self.blade_carry = 0
        # [team] run4: 以下三个是单回合的记录, 每次 do_perform 开头清零: 回合开头放掉待放 lib2 之后的时刻(0 表示没有这回事)、
        # 本回合长按 lib2 被判没放出的次数、最近一次按 lib1 的时刻
        self.resumed_at = 0
        self.hold_aborts = 0
        self.lib1_press_at = 0
        # [team] run4: R 外圈颜色连续认不出的起始时刻和最近一次读数的时刻(lib2_ready 用), 0 表示没有在计
        self.ring_unknown_since = 0
        self.ring_unknown_seen = 0
        # [team] run7(只加日志): 本场第几个绯雪回合(每次 do_perform 加 1, 战斗重置时清零), 只写进汇总日志
        self.turn_index = 0

    def reset_blade_turn(self, start=0):
        """[team] 清零本轮大招态的记录。start 是进入大招态(perform_lib 开始)的时刻, 0 表示当前不在记录中。"""
        self.blade_start = start
        # 枯霜提示第一次出现的时刻, -1 表示还没出现过
        self.prompt_at = -1
        # 枯霜重击: 已按的次数、鼠标累计按住的时长(秒)、确认打出的时刻
        self.heavy_tries = 0
        self.heavy_held = 0
        self.heavy_confirm_at = -1
        # 枯霜重击这一步是否已经结束(确认打出, 或走了兜底), 以及结束的方式: 确认信号名, 或 'fallback:原因'
        self.heavy_done = False
        self.heavy_result = ''
        # 做过一次重击但没等到确认之后, 连续多少轮循环没再看到提示(用来补认"其实打出了")
        self.prompt_missing = 0
        # 本轮的汇总日志是否已经写过
        self.blade_logged = False
        # [team] run4 复核: 本轮进了几次 hiyuki_left 分支(左键位特殊图标), 只写进日志, 用来核对"等不到提示"的计时
        self.left_icon_count = 0

    def switch_out(self, con_full=False):
        """角色切出时重置状态"""
        super().switch_out(con_full)
        # [team] 原来这里清 lib2_count, 现在清本轮大招态的记录。run4: "lib2 待放"标记(lib2_pending)和 blade_carry 故意不在这里清
        self.reset_blade_turn()

    def reset_state(self):
        """[team] run4: 战斗结束/重新读队时(框架对每个角色调用), 把跨回合的"lib2 待放"标记一起清掉。"""
        super().reset_state()
        self.clear_lib2_pending('combat reset')
        self.blade_carry = 0
        # [team] run7(只加日志): 回合序号从头数
        self.turn_index = 0

    def clear_lib2_pending(self, reason):
        """[team] run4: 清掉"lib2 待放"标记, 原来立着的话写一条 INFO。"""
        if self.lib2_pending:
            self.logger.info(f'hiyuki pending liberation cleared: {reason}')
        self.lib2_pending = False
        self.lib2_pending_at = 0

    def note_lib2_pending(self):
        """[team] run4: 大招态这一轮没放出 lib2 就要离场时调用, 决定要不要立"lib2 待放"标记。

        立标记的情况(下次进场提示不可能再来, 等也是白等): 枯霜重击已确认打出; 重击按过但放弃了(tries / give_up);
        等了 NO_PROMPT_LIB2_TIME 秒提示都没出现(no_prompt)。
        不立的情况(下次进场提示还可能来, 照常走等提示的流程): 本阶段预算用完时提示还没出现(budget)、穗穗延奏期限到了没按重击(deadline)。
        T4 16:05:54 和 T6 16:07:50 都是"重击确认打出、R 能量没满": 原来的记录随 switch_out 清掉, T5/T7 进场后各白等了 14s。
        """
        confirmed = self.heavy_confirm_at >= 0
        gave_up = self.heavy_done and (self.heavy_tries > 0 or self.heavy_result == 'fallback:no_prompt')
        if not (confirmed or gave_up):
            return
        if not self.lib2_pending:
            self.lib2_pending_at = time.time()
            self.logger.info(f'hiyuki liberation pending for the next entry ({self.heavy_result}), R ring {self.ring_label()}')
        self.lib2_pending = True

    def do_perform(self):
        # [team] run4: 单回合记录清零(见 __init__ 的说明)
        self.resumed_at = 0
        self.hold_aborts = 0
        self.lib1_press_at = 0
        # [team] run7(只加日志): 回合序号
        self.turn_index += 1
        if self.has_intro:
            self.continues_normal_attack(self.INTRO_NORMAL_ATTACK_TIME)

        # [team] 穗穗延奏入场时放宽 lib1 CD 门槛(有上限), 其余情况与内置一致
        lib_cd_max = self.STANDARD_LIB_CD_MAX
        if self.has_intro and self.check_outro() == 'char_suisui':
            lib_cd_max = self.SUISUI_STANDARD_LIB_CD_MAX

        # [team] run4: 上一回合留下"lib2 待放"(重击已打出、lib2 没放出就离场)而且人还在大招态: 不再等一个不可能出现的提示,
        # R 一可放就长按 lib2(T5 16:06:34 / T7 16:08:07 进场时 R 就是紫色满圈, 却按 no_prompt 兜底各等了 14s)。
        # 返回 None 表示没有这回事, 照常往下走; False 表示这一轮等到预算用完也没放出, 离场(标记保留)
        pending = self.resume_pending_lib2()
        if pending is False:
            self.log_blade_turn(False)
            self.switch_next_char()
            return

        # [team] 常态/大招态判定改用带云端复核的封装(PC 上等同内置单帧判定), 避免云端丢帧导致空切
        in_standard = self.standard_state()
        if in_standard:
            # [team] run4: 确认在常态, 上一次大招态留下的跨回合记录都作废
            self.clear_lib2_pending('back to normal state')
            self.blade_carry = 0
        can_standard = in_standard and self.task.get_cd('liberation') <= lib_cd_max
        if pending:
            # [team] run4: 待放的 lib2 刚放完。这时回到常态、lib1 没有冷却(见 RESUME_STANDARD_TIME_OUT 的说明), 就在同一回合接着
            # 攒回路→lib1→居合, 这样每次上场都有一轮居合; 读不到常态或 lib1 还在冷却, 就和以前一样放完 lib2 离场
            # [team] run4 复核: 另外要求这次 lib2 放得够早(入场 RESUME_ENTRY_MAX 秒内, 已扣冻结); 放得晚就不往后接, 放完离场
            used = self.time_elapsed_accounting_for_freeze(self.last_perform)
            if can_standard and used > self.RESUME_ENTRY_MAX:
                self.logger.info(f'hiyuki pending liberation cast {used:.1f}s after entry, too late to go on in this turn')
                can_standard = False
            if not can_standard:
                self.post_lib_settle()
                self.switch_next_char()
                return
            self.resumed_at = time.time()
            self.logger.info('hiyuki pending liberation cast on entry, go on with normal state -> lib1 in the same turn')
        if can_standard:
            self.perform_standard()

        in_lib = self.lib_state()
        # [team] run4: 两种状态都没读到而队伍界面不在(正在过场里): 等界面回来再判断, 不直接切人。T1 16:03:32 的 lib1 被内置的
        # 0.4s 判成没放出, 她随后切人切进了自己的过场(11 条 not in team), 居合推迟了一整轮
        if not in_lib and self.wait_cutscene():
            in_lib = self.lib_state()
        if in_lib:
            lib_success = self.perform_lib()
            if lib_success:
                # [team] settle 改走 post_lib_settle(): PC 与内置相同; 云端已等到队伍界面回来, 不再额外空等
                self.post_lib_settle()
                self.switch_next_char()
                return

            # [team] run4: 这里的 R 可用判定也改成 lib2_ready()(云端要求紫色满圈)
            elif self.lib_permission and self.lib2_ready():
                if self.hold_liberation():
                    # [team] 同上
                    self.post_lib_settle()
                    self.switch_next_char()
                    return

            # [team] 进了大招态但这一轮没放出 lib2(R 一直没亮): 也写一条汇总日志(放出 lib2 的那条在 hold_liberation 里写)
            self.log_blade_turn(False)

        self.switch_next_char()

    def perform_standard(self):
        timeout = self.FIELD_TIME_OUT
        if self.has_intro and self.check_outro() == 'char_linnai':
            timeout = self.LINNAI_FIELD_TIME_OUT
        # [team] 穗穗延奏入场: 常态阶段上限为入场总预算(起点 last_perform), 大招态再用剩余部分
        elif self.has_intro and self.check_outro() == 'char_suisui':
            timeout = self.SUISUI_FIELD_TIME_OUT
        # [team] run4: 计时起点和等 R 亮起的上限。回合开头放过待放的 lib2 时, 这一段从 lib2 过场结束起算、上限 RESUME_STANDARD_TIME_OUT,
        # 等 R 亮起也不超过它; 其余情况与原来相同(起点 last_perform, 等 R 最多 FIELD_TIME_OUT)
        base = self.last_perform
        lib_wait = self.FIELD_TIME_OUT
        if self.resumed_at > 0:
            base = self.resumed_at
            # [team] run4 复核: 再加一条, 不超过整回合预算(RESUME_TURN_TIME_OUT)的剩余部分
            timeout = min(self.RESUME_STANDARD_TIME_OUT, self.resume_left())
            lib_wait = self.RESUME_STANDARD_TIME_OUT

        # [team] 循环条件改用带云端复核的常态判定, 云端单帧漏检不再提前退出循环
        while self.standard_state() and self.time_elapsed_accounting_for_freeze(base) < timeout:
            self.click_echo(time_out=0)
            self.click_resonance(send_click=False, time_out=0)

            if self.liberation_available():
                # [team] run4: 按 lib1 改走 cast_lib1(): 内置判成没放出时, 再看一眼是不是过场来得晚
                if self.cast_lib1():
                    return

            if self.is_mouse_forte_full():
                self.task.click(key="right")
                self.heavy_click_forte(check_fun=self.is_mouse_forte_full)
                # [team] run4 复核: 回合开头放过待放 lib2 的回合里, 等 R 亮起只用常态阶段剩下的时间(至少 RESUME_LIB_WAIT_MIN 秒);
                # 原来这里固定再等 12s, 不看这一段已经用掉多少
                if self.resumed_at > 0:
                    lib_wait = max(self.RESUME_LIB_WAIT_MIN, timeout - self.time_elapsed_accounting_for_freeze(base))
                self.task.wait_until(self.liberation_available, post_action=self.click_with_interval, time_out=lib_wait)
                # [team] run4: 同上
                if self.cast_lib1():
                    return
            else:
                self.click(interval=0.1)
            self.sleep(0.05)

    def perform_lib(self, pending=False):
        start = time.time()
        timeout = self.FIELD_TIME_OUT
        # [team] 枯霜重击最晚可以开始按的时刻(墙钟), 0 表示不限; 只有穗穗延奏入场有这条线
        heavy_deadline = 0
        # [team] run4: 回合开头放过待放的 lib2、同一回合又进了新的大招态: 穗穗的延奏窗口已经给了那次 lib2, 这一段按内置的
        # FIELD_TIME_OUT 计、不设重击期限(期限到了会跳过重击直接放 0 层 lib2, 而这一轮的 lib2 多半要留到下次进场)
        # [team] run4 复核: 并且不超过整回合预算(RESUME_TURN_TIME_OUT)的剩余部分; 预算到了就带着大招态离场, 下次进场接着打
        if self.resumed_at > 0:
            timeout = min(self.FIELD_TIME_OUT, max(0.0, self.resume_left()))
        elif self.has_intro and self.check_outro() == 'char_linnai':
            timeout = self.LINNAI_FIELD_TIME_OUT
        # [team] 穗穗延奏入场: 大招态只用入场总预算(SUISUI_FIELD_TIME_OUT, 起点 last_perform)的剩余部分, 至少 SUISUI_LIB_MIN_TIME
        elif self.has_intro and self.check_outro() == 'char_suisui':
            timeout = max(self.SUISUI_LIB_MIN_TIME,
                          self.SUISUI_FIELD_TIME_OUT - self.time_elapsed_accounting_for_freeze(self.last_perform))
            # [team] 重击从按下到确认约 FORTE_HEAVY_NEED 秒, 之后 lib2 要在入场后 SUISUI_LIB2_DEADLINE 秒内开始长按
            heavy_deadline = self.last_perform + self.SUISUI_LIB2_DEADLINE - self.FORTE_HEAVY_NEED
        # [team] 开始记录本轮大招态(提示何时出现、重击按了多久、怎么确认的、lib2 何时开始长按), 供汇总日志使用
        self.reset_blade_turn(start)
        # [team] run4: pending=True 表示带着上一回合的"lib2 待放"进来: 重击这一步视为已经结束, R 一可放就长按;
        # R 还没亮就照常普攻/居合等它, 本阶段预算用完还没亮就离场(标记保留)
        if pending:
            self.heavy_done = True
            self.heavy_result = 'pending'
            self.heavy_confirm_at = start

        is_timeout = False

        # [team] 循环条件改用带云端复核的大招态判定, 云端单帧漏检不再提前结束大招态(否则居合没打完就兜底放 lib2/切人)
        while self.lib_state() and self.time_elapsed_accounting_for_freeze(start) < timeout:
            # 优化图像识别日志和复用
            # [team] 枯霜提示的识别挪到 F 击破和声骸之前: 提示在、重击这一步还没结束时(heavy_pending), 这一轮循环不按 F、声骸和 E,
            # 直接去按重击。run3 T2 就是先按了 F, 重击的 0.69s 长按落在击破过场里没打出; T1/T4 是提示出现的同一轮先放了声骸
            lib_heavy_avail = self.lib_heavy_available()
            # [team] 云端: 这一帧提示分数在 0.55-0.7 之间时, 既不能当"没有提示"去按 F/声骸/E 或走预算兜底(run3 T2 就是提示在的时候按了 F),
            # 也不够算"出现": 先不按键复核最多 CLOUD_FORTE_UNSURE_WAIT 秒, 拿到确定的读数再往下走。PC 不进这个分支
            if not lib_heavy_avail and not self.heavy_done and self.forte_prompt_unsure():
                lib_heavy_avail = self.confirm_forte_prompt()
            self.logger.debug(f"hiyuki find mouse_forte: {lib_heavy_avail}")
            # [team] run4: 带着"lib2 待放"进来却看到了枯霜提示: 说明上次重击其实没打出(确认打出的标志就是提示消失), 撤掉标记, 先按重击
            if lib_heavy_avail and self.heavy_result == 'pending':
                self.clear_lib2_pending('forte prompt is visible, do the forte heavy first')
                self.heavy_done = False
                self.heavy_result = ''
                self.heavy_confirm_at = -1
            # [team] 记下提示第一次出现的时刻, 并判断要不要走兜底(不再等枯霜重击)
            self.track_forte_prompt(lib_heavy_avail, start)
            heavy_pending = lib_heavy_avail and not self.heavy_done
            # [team] run4: 重击这一步已经结束(确认打出、走了兜底、或带着"lib2 待放"进来)时, R 可放就先长按 lib2, 排在 F 击破和声骸
            # 之前(16:07:00 切人前连按 F 4.25s 没有效果)。带标记进场时就是在这里的第一轮循环放出 lib2
            if self.heavy_done and self.lib_permission and self.lib2_ready():
                if self.hold_liberation():
                    return True
            if not heavy_pending:
                self.f_break()
                self.click_echo(time_out=0)

            is_timeout = self.time_elapsed_accounting_for_freeze(start) >= timeout - 0.5
            # [team] 本阶段预算快用完而提示一直没来: 不再等枯霜重击。走了这条兜底, 下面马上就长按 R(0 层归刃, 收不回来), 所以云端要求提示
            # 确实不在(forte_prompt_gone: 分数低于 0.55 且队伍界面在), 不能只凭这一帧没到 0.7; PC 条件不变
            if is_timeout and not heavy_pending and not self.heavy_done and (not self.task.is_browser() or self.forte_prompt_gone()):
                self.forte_heavy_fallback('budget')
            # [team] 内置条件是"重击计数够了或快超时"。现在是"枯霜重击这一步已经结束": 确认打出, 或走了兜底。重击没确认之前 R 亮着也不按。
            # run4: R 可用改成 lib2_ready()(云端要求紫色满圈)
            if self.lib_permission and self.lib2_ready() and self.heavy_done:
                if self.hold_liberation():
                    return True

            # 注意确认 click_resonance 的返回值类型，防止 TypeError
            # [team] 这一轮要按枯霜重击时跳过 E
            res_resonance = None if heavy_pending else self.click_resonance(send_click=False, time_out=0)
            if res_resonance and res_resonance[0]:
                if is_timeout:
                    break
                self.continues_normal_attack(self.POST_RES_NORMAL_ATTACK_TIME)
            # [team] 原来的条件是 self.lib_heavy_available(), 进来后按内置 heavy_click_forte(提示单帧读不到就松手), 然后 0.5s 内 R 亮就
            # 长按 lib2。现在: 只在重击这一步还没结束时进来; 快超时也照样打(原来直接 break, 等于放弃这次重击); 按住并等确认
            # 交给 forte_heavy(); 只有确认打出后才在这里长按 lib2, 没确认就回到循环(提示还在会再按一次, 否则由兜底放行)
            elif heavy_pending:
                if heavy_deadline > 0 and time.time() > heavy_deadline:
                    self.forte_heavy_fallback('deadline')
                elif self.wait_locked(self.WAIT_LOCK_TIME_OUT) and self.forte_heavy():
                    # [team] 确认打出时 R 已经亮了就立刻长按; R 还没亮(能量不够)就回到循环继续普攻/居合, 等 R 亮了由上面的分支长按。
                    # run4: R 可用改成 lib2_ready()。T4 16:05:54.41 重击确认的那一刻, R 上还停着 0.1 的冷却数字(日志 cd refreshed:
                    # liberation 0.1): 白色数字让图标框"有白色", 0.1 又低于 0.2 的冷却门槛, 通用判定就读成"可用", 而外圈是没满的蓝圈,
                    # 结果按住 R 站了 8s 没进过场、挨了两下、带 0.93 协奏离场
                    if self.lib_permission and self.lib2_ready() and self.hold_liberation():
                        return True
            elif bool(self.task.find_one('hiyuki_left', threshold=0.5)):
                # [team] run4 复核: 只计数, 写进汇总日志
                self.left_icon_count += 1
                self.task.wait_until(lambda: not bool(self.task.find_one('hiyuki_left', threshold=0.5)),
                                     post_action=self.click, time_out=3.0)
                if is_timeout:
                    break
                self.sleep(0.1)
            # [team] 阈值按环境取值: 云端 CLOUD_RIGHT_THRESHOLD(0.65), PC 仍为 0.5
            elif bool(self.task.find_one('hiyuki_right', threshold=self.right_threshold())):
                self.task.click(key="right", interval=1.0)
                self.sleep(0.1)
            else:
                self.click()

            self.sleep(0.05)
        
        # 循环外的兜底判定
        # [team] 枯霜重击已确认打出但 R 还没亮就出了循环: 再等一小会 R(穗穗延奏入场时不超过 lib2 期限), 没确认打出时不等
        latest = heavy_deadline + self.FORTE_HEAVY_NEED if heavy_deadline > 0 else 0
        # [team] run4 复核: 回合开头放过待放 lib2 的回合, 这段等待也只用整回合预算的剩余部分(原来不管用掉多少都再等 3s)
        if self.resumed_at > 0:
            latest = time.time() + max(0.0, self.resume_left())
        self.wait_lib2_energy(latest)
        # [team] run4: R 可用改成 lib2_ready()
        if self.lib_permission and self.lib2_ready():
            if self.hold_liberation():
                self.logger.warning('hiyuki perform lib2 (final fallback)')
                # [team] 这里原有的 lib2_count 清零随计数一起删除
                return True

        # [team] run4: 这一轮没放出 lib2: 记下已经在大招态里打了多久, 并决定要不要给下次进场留"lib2 待放"标记
        self.blade_carry += max(0.0, self.time_elapsed_accounting_for_freeze(start))
        self.note_lib2_pending()
        return False

    def lib_heavy_available(self):
        return bool(self.task.find_one('hiyuki_lib_forte', threshold=0.7))

    def track_forte_prompt(self, prompt, start):
        """[team] 大招态每轮循环调用一次: 记下枯霜提示第一次出现的时刻, 并判断枯霜重击这一步要不要就此结束。

        prompt 是这一帧有没有看到提示, start 是进入大招态的时刻。下面几种情况会把 heavy_done 置真, 之后 R 一亮就长按 lib2:
        - 做过重击但当时没等到确认, 之后连续 2 轮循环提示都不在: 补认为已打出(prompt_gone_late);
        - 重击已经按满 FORTE_HEAVY_MAX_TRIES 次, 提示还在: 兜底 tries;
        - 提示出现后超过 FORTE_HEAVY_GIVE_UP 秒还没确认(比如一直锁不上敌人): 兜底 give_up;
        - 进入大招态后超过 NO_PROMPT_LIB2_TIME 秒(已扣冻结)提示一直没出现: 兜底 no_prompt。run4: 这段时间把同一次大招态里
          前几个回合已经在场的时长(blade_carry)也算上; 之前没进过大招态循环时它是 0, 与原来相同。T2 16:04:01 进场时已在大招态
          (T1 的 lib1 被误判后切走), 提示在 +8.3s 才出现, 那一轮打出了全场最高的 lib2, 所以"进场已在大招态"本身不能当成提示不会来。
        """
        now = time.time()
        if prompt and self.prompt_at < 0:
            self.prompt_at = now
        if self.heavy_done:
            return
        if self.heavy_tries > 0:
            self.prompt_missing = self.prompt_missing + 1 if not prompt and self.forte_prompt_gone() else 0
            if self.prompt_missing >= 2:
                self.heavy_done = True
                self.heavy_result = 'prompt_gone_late'
                self.heavy_confirm_at = now
                self.logger.info(f'hiyuki forte heavy confirmed late: prompt gone {now - self.prompt_at:.1f}s after it appeared')
            elif prompt and self.heavy_tries >= self.FORTE_HEAVY_MAX_TRIES:
                self.forte_heavy_fallback('tries')
        if self.heavy_done:
            return
        if self.prompt_at < 0:
            if self.time_elapsed_accounting_for_freeze(start) + self.blade_carry >= self.NO_PROMPT_LIB2_TIME:
                self.forte_heavy_fallback('no_prompt')
        elif now - self.prompt_at >= self.FORTE_HEAVY_GIVE_UP:
            self.forte_heavy_fallback('give_up')

    def forte_heavy_fallback(self, reason):
        """[team] 不再等枯霜重击(兜底): 记下原因并写 INFO 日志, 之后 R 能用就长按 lib2。"""
        self.heavy_done = True
        self.heavy_result = f'fallback:{reason}'
        prompt = f'+{self.prompt_at - self.blade_start:.1f}s' if self.prompt_at >= 0 else 'never'
        # [team] run4 复核: 日志带上 blade_carry(之前回合算进来的大招态时长)和本轮 hiyuki_left 的次数, 下次实测用来核对 no_prompt 的计时
        self.logger.info(f'hiyuki forte heavy fallback {reason} at +{time.time() - self.blade_start:.1f}s: prompt seen at {prompt}, '
                         f'heavy held {self.heavy_held:.2f}s (tries {self.heavy_tries}), hold liberation when available, '
                         f'blade time carried from earlier turns {self.blade_carry:.1f}s, left icon {self.left_icon_count}')

    def forte_heavy(self):
        """[team] 按住重击打出枯霜重击, 并等到能确认它已经打出。确认了返回信号名(并置 heavy_done), 没等到返回空串。

        代替内置的 heavy_click_forte(check_fun=self.lib_heavy_available): 那个函数在提示单帧读不到时就松手, run3 的 5 次长按
        分别只按了 0.03、0.07、0.18、0.69、0.95s, 只有 0.95s 那次打出。
        这里: 按下后至少按住 FORTE_HEAVY_MIN_HOLD 秒, 最长 FORTE_HEAVY_MAX_HOLD 秒, 松手后不按任何键继续等(T3 松手后重击照常打完,
        期间没有普攻), 直到看到下面的信号或从按下起满 FORTE_HEAVY_CONFIRM_TIME_OUT 秒:
        - prompt_gone: 回路位置的枯霜提示消失(forte_prompt_gone), 云端要连续 2 帧。
        run4 更正: 原来还有一个云端信号 ring_purple(R 外圈由蓝变紫), 当时以为变紫表示得到归刃层数。run4 的录像说明紫色满圈只表示
        R 能量已满: T2 重击前就是紫圈, T5/T7 进场就是紫圈, T3 是重击回的能量正好把圈补满, T4/T6 重击打出了圈仍是蓝的。
        能量被别的攻击补满时它会把没打出的重击误认成打出, 所以不再用它确认重击。run4 的 4 次重击都由 prompt_gone 在按下后
        2.95-3.10s 确认(T3 那次两个信号同时出现), 去掉它不影响这 4 次。外圈颜色改在 lib2_ready() 里当"R 能不能放"用。
        整个过程不按 R。长按期间战斗结束抛异常时由 finally 松开鼠标。
        """
        need = 2 if self.task.is_browser() else 1
        gone = 0
        signal = ''
        held = 0
        self.heavy_tries += 1
        # [team] run4: 外圈颜色只写进日志, 方便核对重击前后能量有没有满
        self.logger.debug(f'hiyuki forte heavy start try {self.heavy_tries} ring {self.ring_label()}')
        start = time.time()
        self.task.mouse_down()
        try:
            while time.time() - start < self.FORTE_HEAVY_CONFIRM_TIME_OUT:
                self.sleep(0.05)
                elapsed = time.time() - start
                if elapsed < self.FORTE_HEAVY_MIN_HOLD:
                    continue
                gone = gone + 1 if self.forte_prompt_gone() else 0
                # [team] run4: 只认提示消失, 不再认 R 外圈变紫
                if gone >= need:
                    signal = 'prompt_gone'
                    break
                if held == 0 and elapsed >= self.FORTE_HEAVY_MAX_HOLD:
                    self.task.mouse_up()
                    held = elapsed
        finally:
            if held == 0:
                self.task.mouse_up()
                held = time.time() - start
        self.heavy_held += held
        if signal:
            self.heavy_done = True
            self.heavy_result = signal
            self.heavy_confirm_at = time.time()
            self.logger.debug(f'hiyuki forte heavy confirmed by {signal} {self.heavy_confirm_at - start:.2f}s after press, '
                              f'ring {self.ring_label()}')
        else:
            self.logger.info(f'hiyuki forte heavy not confirmed {time.time() - start:.1f}s after press '
                             f'(try {self.heavy_tries}, held {held:.2f}s)')
        self.sleep(0.05)
        return signal

    def forte_prompt_gone(self):
        """[team] 枯霜提示是否已经消失(用于确认重击打出)。要求队伍界面在(过场或黑屏里读不到提示不算)。

        云端用比识别阈值低的 CLOUD_FORTE_GONE_THRESHOLD: 提示在的时候分数会在 0.7 上下抖, 低于 0.55 才算真的没了; PC 仍用内置 0.7。
        """
        if not self.task.in_team()[0]:
            return False
        threshold = self.CLOUD_FORTE_GONE_THRESHOLD if self.task.is_browser() else 0.7
        return not self.task.find_one('hiyuki_lib_forte', threshold=threshold)

    def forte_prompt_unsure(self):
        """[team] 云端专用: 这一帧枯霜提示的分数不低于 CLOUD_FORTE_GONE_THRESHOLD(0.55)。

        只在 lib_heavy_available() 为假(没到 0.7)之后调用, 表示"提示可能在": 没到识别阈值, 但也没低到能算消失。
        PC 恒为 False(PC 上出现和消失用的是同一个 0.7, 没有中间地带)。
        """
        return self.task.is_browser() and bool(self.task.find_one('hiyuki_lib_forte', threshold=self.CLOUD_FORTE_GONE_THRESHOLD))

    def confirm_forte_prompt(self):
        """[team] 云端专用: 提示读数不确定(forte_prompt_unsure)时, 不按任何键逐帧复核, 最多 CLOUD_FORTE_UNSURE_WAIT 秒; 返回提示在不在。

        - 任一帧分数到了识别阈值 0.7: 在;
        - 连续 2 帧确实消失(forte_prompt_gone: 分数低于 0.55 且队伍界面在): 不在;
        - 到时间这两样都没等到: 最后一帧分数仍不低于 0.55 就按"在"处理(提示不在时最高只有 0.45, 而这里已经连着几帧都高于它), 否则按不在。
        返回"在"时调用方当成看到了提示, 这一轮去按枯霜重击。
        """
        start = time.time()
        gone = 0
        while time.time() - start < self.CLOUD_FORTE_UNSURE_WAIT:
            self.sleep(0.05)
            if self.lib_heavy_available():
                return True
            gone = gone + 1 if self.forte_prompt_gone() else 0
            if gone >= 2:
                return False
        present = self.forte_prompt_unsure()
        self.logger.info(f'hiyuki forte prompt still unsure after {time.time() - start:.2f}s, treat as {"present" if present else "absent"}')
        return present

    def lib_ring_color(self):
        """[team] 大招态里 R 图标外圈的颜色: 'blue'、'purple', 认不出返回空串。

        run4 更正含义: 外圈是 lib2 的能量条。蓝色 = 能量没满(只亮一段弧, lib2 放不出), 紫色满圈 = 能量已满(lib2 可放)。
        它不表示归刃层数: run4 里 T2 重击前就是紫圈; T5 16:06:34 / T7 16:08:07 带着上一回合打出的重击进场, 一进场就是紫圈;
        T3 是重击回的能量把圈补满才变紫; T4 16:05:54 / T6 16:07:50 重击打出了, 圈仍是没满的蓝圈, R 图标是暗的, T4 按住 R 8s 没有过场。
        (run3 当时的记录: T3 重击命中的同一帧变紫, T1 一进大招态就是紫色; 紫圈的两轮 lib2 末段 173787 / 202708, 蓝圈的两轮
        112615 / 88496。当时据此认为紫色代表层数; 按 run4 的录像, 颜色只说明能量满没满。)
        取 box_liberation 放大到包住外圈的框, 用现有的 calculate_color_percentage 按颜色范围统计占比, 不需要新模板。
        """
        box = self.task.get_box_by_name('box_liberation').scale(1.46, 1.64)
        blue = self.task.calculate_color_percentage(self.LIB_RING_BLUE_COLOR, box)
        purple = self.task.calculate_color_percentage(self.LIB_RING_PURPLE_COLOR, box)
        if blue >= self.LIB_RING_BLUE_MIN:
            return 'blue'
        if blue <= self.LIB_RING_BLUE_GONE and purple >= self.LIB_RING_PURPLE_MIN:
            return 'purple'
        return ''

    def ring_label(self):
        """[team] run4: 写日志用的 R 外圈状态: 云端是 blue / purple / unknown, PC 不读颜色, 写 n/a。"""
        if not self.task.is_browser():
            return 'n/a'
        return self.lib_ring_color() or 'unknown'

    def lib2_ready(self):
        """[team] run4: lib2 现在能不能放。PC: 与原来相同, 通用的 liberation_available()。

        云端另外要求 R 外圈读成紫色满圈(lib_ring_color() == 'purple', 能量已满)。通用判定只看图标框里有没有白色像素、
        冷却数字是否大于 0.2: T4 16:05:54.41 能量没满(蓝圈), R 上停着 0.1 的冷却数字, 白色数字加上"0.1 不算冷却"就读成了可用。
        外圈读成蓝色(确认能量没满)一律不放。外圈颜色认不出(特效盖住, 或者换了画质后颜色范围对不上)时不能永远卡住 lib2:
        通用判定连续可用满 LIB2_UNKNOWN_RING_WAIT 秒就放行, 之后仍由长按里的"没进过场就松手"兜底。
        本回合长按已经被判"没放出" LIB2_HOLD_MAX_ABORTS 次(PC 是 1 次)后也返回 False, 这一回合不再长按。
        """
        # [team] run4 复核: PC 一个回合只允许 1 次没放出的长按(PC 一次会按满 8s), 云端 LIB2_HOLD_MAX_ABORTS 次
        if self.hold_aborts >= (self.LIB2_HOLD_MAX_ABORTS if self.task.is_browser() else 1):
            return False
        if not self.liberation_available():
            self.ring_unknown_since = 0
            return False
        if not self.task.is_browser():
            return True
        ring = self.lib_ring_color()
        if ring:
            self.ring_unknown_since = 0
            return ring == 'purple'
        # 外圈颜色认不出: 通用判定连续可用满 LIB2_UNKNOWN_RING_WAIT 秒才放行(两次读数隔了 0.5s 以上就重新计)
        now = time.time()
        if self.ring_unknown_since <= 0 or now - self.ring_unknown_seen > 0.5:
            self.ring_unknown_since = now
        self.ring_unknown_seen = now
        return now - self.ring_unknown_since >= self.LIB2_UNKNOWN_RING_WAIT

    def hold_castable(self):
        """[team] run4: 云端长按 lib2 期间, R 现在看起来是否可放(可放就继续按)。只在 is_browser() 时调用, PC 用内置的循环条件。

        lib2_ready() 为真, 或者 R 上显示着不超过 HOLD_LIB_CD_WAIT 秒的冷却数字(内置"冷却快转好了就按着等"的本意, 只是不再把
        "没有冷却数字"也算进来)。真在蓄力时图标一直是白的、外圈一直是紫的(T2 16:04:14.7-16.2、T3、T7 的蓄力帧)。
        """
        if self.lib2_ready():
            return True
        return self.has_cd('liberation') and self.task.get_cd('liberation') <= self.HOLD_LIB_CD_WAIT

    def hud_hidden(self):
        """[team] run4: 队伍界面是否确实不在(进了过场)。云端要连续两帧都不在, 单帧漏检不算; PC 与内置一样看单帧。"""
        if self.task.in_team()[0]:
            return False
        if not self.task.is_browser():
            return True
        self.task.next_frame()
        return not self.task.in_team()[0]

    def wait_cutscene(self):
        """[team] run4: 队伍界面此刻不在(过场里)就等它回来, 最多 LIB_HUD_WAIT 秒; 返回是否确实等过一段过场。

        界面在、或不到 LIB_CUTSCENE_MIN 秒就回来了(漏检)返回 False。等过的这段按过场计入冻结时长, 和内置 click_liberation 一样,
        不占在场预算。等待期间置 in_liberation, 避免过场里读不到界面被当成脱战。
        """
        if not self.hud_hidden():
            return False
        start = time.time()
        self.task.in_liberation = True
        try:
            self.task.wait_until(lambda: self.task.in_team()[0], time_out=self.LIB_HUD_WAIT)
        finally:
            self.task.in_liberation = False
        duration = time.time() - start
        if duration < self.LIB_CUTSCENE_MIN:
            return False
        self.add_freeze_duration(start, duration)
        self.logger.info(f'hiyuki party HUD was hidden for {duration:.1f}s (cut-scene), check the state again')
        return True

    def cast_lib1(self):
        """[team] run4: 按 lib1(见心)。内置 click_liberation 返回成功就是成功; 它判成"没放出"时, 从按键起再等到 LIB1_CONFIRM_TIME 秒,
        看队伍界面有没有消失: 消失了就等过场结束, 按已放出处理。

        T1 16:03:32.22 按下 R, 内置只等 0.4s 就判失败, 界面实际在按下后 0.56-1.12s 才消失(录像 160332_776 还在, 160333_340 已是过场)。
        多等的这段继续普攻(过场开始后点击无效); R 其实没亮、通用判定误读成可用时(T6 16:07:28.55 有一次)最多多耗 1s 普攻。PC 也生效。
        """
        self.lib1_press_at = time.time()
        if self.click_liberation():
            self.logger.debug('hiyuki perform lib1')
            return True
        wait = self.LIB1_CONFIRM_TIME - (time.time() - self.lib1_press_at)
        if wait > 0:
            self.task.wait_until(lambda: not self.task.in_team()[0], post_action=self.click_with_interval, time_out=wait)
        if not self.wait_cutscene():
            return False
        self.record_liberation_use()
        self.logger.info('hiyuki lib1 was cast after all: the cut-scene started later than the builtin check waits')
        return True

    def resume_pending_lib2(self):
        """[team] run4: 进场时处理上一回合留下的"lib2 待放"。返回 None: 没有待放(或已作废), 照常走; True: lib2 已放出;
        False: 在大招态里等到预算用完也没放出(R 一直没满), 这一轮该离场了。

        - 标记超过 LIB2_PENDING_EXPIRE 秒: 作废;
        - 人已经回到常态(读到常态的锁定图标): 作废;
        - 两种锁定图标都没读到(没锁上敌人): 边普攻边等最多 WAIT_LOCK_TIME_OUT 秒重新锁定, 还读不到大招态就照常走(标记留着);
        - 在大招态: 进大招态循环, 重击这一步视为已结束, R 一可放(云端: 紫色满圈)就长按 lib2。
        """
        if not self.lib2_pending:
            return None
        if time.time() - self.lib2_pending_at > self.LIB2_PENDING_EXPIRE:
            self.clear_lib2_pending(f'older than {self.LIB2_PENDING_EXPIRE:.0f}s')
            return None
        if not self.lib_state():
            if self.has_long_action():
                self.clear_lib2_pending('back to normal state')
                return None
            if not self.wait_locked(self.WAIT_LOCK_TIME_OUT):
                return None
        self.logger.info(f'hiyuki enters with a pending liberation (set {time.time() - self.lib2_pending_at:.1f}s ago), '
                         f'R ring {self.ring_label()}: hold liberation as soon as it is usable')
        return bool(self.perform_lib(pending=True))

    def resume_left(self):
        """[team] run4 复核: 回合开头放过待放 lib2 的回合里, 整回合在场预算(RESUME_TURN_TIME_OUT, 从 last_perform 计, 已扣冻结)还剩多少秒; 用完了是负数。"""
        return self.RESUME_TURN_TIME_OUT - self.time_elapsed_accounting_for_freeze(self.last_perform)

    def wait_lib2_energy(self, latest=0):
        """[team] 枯霜重击已确认打出、但出循环时 R 还没亮: 还在大招态就边普攻边再等最多 CONFIRMED_LIB2_WAIT 秒, 等到了由后面的兜底判定长按。

        latest > 0 时不超过这个墙钟时刻(run4 复核: 但重击确认后的头 LIB2_RING_SETTLE 秒总是给)。重击没确认打出时不等, 与原来一样直接走兜底判定。
        """
        # [team] run4: R 可用改成 lib2_ready()(云端要求紫色满圈), 等的也是它
        if self.heavy_confirm_at < 0 or not self.lib_permission or self.lib2_ready() or not self.has_long_action2():
            return
        wait = self.CONFIRMED_LIB2_WAIT
        if latest > 0:
            wait = min(wait, latest - time.time())
        # [team] run4 复核: 重击刚确认时至少等到确认后 LIB2_RING_SETTLE 秒(期限已过也等), 给外圈变紫留一点时间
        wait = max(wait, self.LIB2_RING_SETTLE - (time.time() - self.heavy_confirm_at))
        if wait > 0 and not self.task.wait_until(self.lib2_ready, post_action=self.click, time_out=wait):
            self.logger.info(f'hiyuki liberation still not available {wait:.1f}s after the blade loop ended (heavy was confirmed)')

    def log_blade_turn(self, lib2_hold, hold_start=0, ring='', hold_time=0.0):
        """[team] 每轮大招态写一条 INFO 汇总, 下次跑完只看日志就能核对: 提示何时出现、重击按了多久、怎么确认的、lib2 何时开始长按。

        时间都是相对进入大招态(lib1 结束)的墙钟秒数; lib2_hold 为真表示 lib2 已放出(hold_start 是开始长按的时刻), 为假表示这一轮没放出。
        run4: 这条日志改在长按确实进了过场之后写(原来在开始长按时写, T4 那次没放出也写成了"hold started"); 末尾加三项:
        R 外圈状态(长按开始时/离场时, 云端 blue / purple / unknown)、"lib2 待放"标记(放出的这次是不是上一回合留下的; 没放出时有没有立起)、
        本回合长按被判没放出的次数。
        run4 复核: 再加 blade_carry、本轮 hiyuki_left 次数、是不是"放完待放 lib2 接着打"的那一段、入场到现在的在场时长(已扣冻结)。
        run7(只加日志, 加在行尾): 本场第几个绯雪回合(turn); lib2 放出时再加 hold_time = 从开始长按到队伍界面消失(进过场)的墙钟秒数。
        它是归刃层数的粗略旁证: run6 日志折算 T1(2 层)3.31s, T2-T4(1 层)2.32/2.15/2.20s, 多 1 层约多 1s(2 层只有这一个样本;
        R 被别的动作压暗时也会变长, run4 的 1 层有过 3.2-3.8s, 所以只能和帧上的图标对着看)。
        层数本身没有读: 归刃图标在居中排列的增益栏里, 位置随增益个数变(run6 T1 是 5 个里的第 4 个, T2 排最左), 和旁边的增益同是
        蓝色六边形, 层数是角上一个很小的数字("2"; 1 层不写数字); 没有它的模板, 固定位置取色分不出是哪一个图标, 所以不做像素读数。
        """
        if self.blade_start <= 0 or self.blade_logged:
            return
        self.blade_logged = True
        now = hold_start if hold_start > 0 else time.time()
        prompt = f'+{self.prompt_at - self.blade_start:.1f}s' if self.prompt_at >= 0 else 'never'
        if self.heavy_result == 'pending':
            heavy = 'heavy done in an earlier turn'
        elif self.heavy_confirm_at >= 0:
            heavy = f'confirmed by {self.heavy_result} at +{self.heavy_confirm_at - self.blade_start:.1f}s'
        else:
            heavy = self.heavy_result if self.heavy_done else 'fallback:budget'
        if lib2_hold:
            lib2 = f'liberation hold started at +{now - self.blade_start:.1f}s (entry +{now - self.last_perform:.1f}s)'
        else:
            lib2 = f'liberation not cast, left blade loop at +{now - self.blade_start:.1f}s'
        self.logger.info(f'hiyuki blade turn: prompt seen at {prompt}, heavy held {self.heavy_held:.2f}s (tries {self.heavy_tries}), '
                         f'{heavy}, {lib2}, R ring {ring or self.ring_label()}, pending {self.lib2_pending}, '
                         f'hold aborts {self.hold_aborts}, carried {self.blade_carry:.1f}s, left icon {self.left_icon_count}, '
                         f'{"same turn after a pending liberation, " if self.resumed_at > 0 else ""}'
                         f'on field {self.time_elapsed_accounting_for_freeze(self.last_perform):.1f}s, turn {self.turn_index}'
                         f'{f", R held {hold_time:.2f}s until the cut-scene" if lib2_hold else ""}')

    def payoff_timing(self):
        """[team] run7(只加日志): 此刻距穗穗、千咲上一次离场各过了多久, 写成一段文字; 在开始长按 lib2 时取。

        秒数用 time_elapsed_accounting_for_freeze(已扣程序记下的大招过场, 近似塔计时; 枯霜重击自带的时停没有扣)。full con 表示那次离场
        时协奏读满(两人都是治疗位, 框架只给治疗位记这个时刻), 不等于游戏真的给了延奏。队友还没下过场写 n/a; 每场第一回合的数可能是上一场留下的。
        用途: 核对 lib2 落在哪些增益里。run6 复盘和 run7 调研读帧的结果(working/run6/assess_result.md): 千咲延奏的三角图标约 20 塔秒
        (T2: 232941_186 在, 232952_538 变灰, 232956_599 没了), 穗穗延奏的燕子约 25、马头约 31 塔秒; lib2 在千咲离场后 21.6-25.3、
        穗穗离场后约 14 塔秒。三角图标消失后千咲的效果还在不在(技能文本: 窗口内触发后再持续 15s)未核实。只读队友的 BaseChar 公共属性,
        不改任何状态。
        """
        parts = []
        for short, name in (('suisui', 'char_suisui'), ('chisa', 'char_chisa')):
            char = next((c for c in self.task.chars if c and c.char_name == name), None)
            if char is None or char.last_switch_time < 0:
                parts.append(f'since_{short}_left=n/a')
                continue
            parts.append(f'since_{short}_left={self.time_elapsed_accounting_for_freeze(char.last_switch_time):.1f}s '
                         f'(full con {char.last_full_con_switch_time == char.last_switch_time})')
        return ', '.join(parts)

    def standard_state(self):
        """[team] 常态锁定判定: PC 上等同内置 has_long_action() 单帧判定。

        云端(is_browser)单帧漏检时, 若已是大招态则立即返回 False; 否则在 CLOUD_RECHECK_TIME 内边普攻边复核。
        """
        if self.has_long_action():
            return True
        if not self.task.is_browser() or self.has_long_action2():
            return False
        return bool(self.task.wait_until(self.has_long_action, post_action=self.click_with_interval,
                                         time_out=self.CLOUD_RECHECK_TIME))

    def lib_state(self):
        """[team] 大招态锁定判定: PC 上等同内置 has_long_action2() 单帧判定。

        云端(is_browser)单帧漏检时, 若已回到常态则立即返回 False; 否则在 CLOUD_RECHECK_TIME 内边普攻边复核。
        """
        if self.has_long_action2():
            return True
        if not self.task.is_browser() or self.has_long_action():
            return False
        return bool(self.task.wait_until(self.has_long_action2, post_action=self.click_with_interval,
                                         time_out=self.CLOUD_RECHECK_TIME))

    def wait_locked(self, time_out):
        """等到重新锁定敌人(has_long_action2 为真)再返回 True; 等满 time_out 仍未锁上返回 False。

        期间用 post_action=self.click 持续普攻——既维持/重新锁定敌人, 又不空转。
        用于重击/大招前: 避免在"敌人刚死、新敌未锁"的窗口里空放。
        """
        return bool(self.task.wait_until(self.has_long_action2, post_action=self.click, time_out=time_out))

    def right_threshold(self):
        """[team] hiyuki_right 模板阈值: 仅云端(is_browser)提高到 CLOUD_RIGHT_THRESHOLD, PC 保持内置 0.5。"""
        return self.CLOUD_RIGHT_THRESHOLD if self.task.is_browser() else 0.5

    def post_lib_settle(self):
        """[team] 放完 lib2 后、切人前的 settle: PC 与内置一致, 固定等 POST_LIB_SETTLE。

        云端 hold_liberation 已经等到队伍界面回来(过场约 5.6s), settle 改为从松开 R 起算: 过场里早就过了这 0.5s 就不再空等,
        界面一回来就切人。run3 里内置的 3s 等待 + 0.5s settle 都落在过场里, 实际也是界面回来的第一帧切走并带上变奏(4/4),
        所以这样改不会比 run3 更早切, 也不会因为多等界面而每轮多站 0.5s。
        """
        if not self.task.is_browser():
            self.sleep(self.POST_LIB_SETTLE)
            return
        remaining = self.POST_LIB_SETTLE - (time.time() - self.lib2_release_time)
        if remaining > 0:
            self.sleep(remaining)

    def hold_liberation(self):
        if not self.task.use_liberation:
            return False
        last_click = 0
        self.logger.debug('hold_liberation start')
        # [team] run4: 汇总日志改到确实进了过场之后写(见 log_blade_turn); 这里先记下开始长按时 R 外圈的状态
        ring = self.ring_label()
        # [team] run7(只加日志): 开始长按这一刻距穗穗、千咲离场多久; lib2 确实放出后才写进日志
        timing = self.payoff_timing()
        start = time.time()
        # [team] run4: 最近一次看到 R 可放的时刻, 以及这次长按是不是因为"R 一直不可放"而中止
        ready_at = start
        aborted = False
        # [team] 长按期间 sleep 里的战斗检查可能抛"战斗结束"异常, 用 try/finally 保证一定松键 (原来的 send_key_up 移到 finally), 否则云端浏览器里大招键会一直按着
        try:
            # [team] run4: 内置条件是 in_team and (liberation_available() or get_cd('liberation') <= 1.5) and 没超时。
            # R 上没有冷却数字时 get_cd 返回 0, "<= 1.5" 恒成立, 整个条件退化成"界面在就按满 8s": T4 16:05:54-16:06:02 能量没满,
            # 就这样按住 R 站了 8s。云端改成: 界面消失(连续两帧)或到 HOLD_LIB_TIME_OUT 结束; 另外按满 LIB2_HOLD_CHECK_TIME 秒后,
            # 如果最近 LIB2_HOLD_READY_GAP 秒内都没见过 R 可放(hold_castable, 不再把"没有冷却数字"算作可以继续按), 判为没放出、松手。
            # PC 的循环条件保持内置原样(蓄力时 R 图标保持白色只在云端录像上核对过); PC 和云端共同的改动只有下面"没进过场就返回 False"
            while not self.hud_hidden() and time.time() - start < self.HOLD_LIB_TIME_OUT:
                now = time.time()
                if not self.task.is_browser():
                    if not (self.liberation_available() or self.task.get_cd('liberation') <= self.HOLD_LIB_CD_WAIT):
                        break
                elif self.hold_castable():
                    ready_at = now
                elif now - start >= self.LIB2_HOLD_CHECK_TIME and now - ready_at >= self.LIB2_HOLD_READY_GAP:
                    aborted = True
                    break
                if now - start > last_click:
                    self.task.send_key_down(self.get_liberation_key())
                    last_click += 0.2
                self.sleep(0.05)
        finally:
            self.task.send_key_up(self.get_liberation_key())
        release = time.time()
        # [team] run4: 松手时界面还在(中止或按满上限), 或界面只消失了一瞬间(不是过场): 这次没放出, 返回 False, 调用方回去继续打。
        # 这种情况不记冻结时长(这段时间游戏在走), 不写"已放出"的汇总, "lib2 待放"标记不动。
        # 原来不管有没有进过场都返回 True, T4 那次按完 8s 就当成放出了直接切人。PC 也生效: lib2 一定有过场, 没进过场就是没放出
        cutscene = 0.0
        hidden = not aborted and self.hud_hidden()
        if not hidden and not aborted and not self.task.is_browser():
            # [team] run4, PC: 内置条件可能在界面消失之前就结束循环(R 图标变了), 这时再看 1s 界面会不会消失, 免得把已经放出的 lib2 判成没放出
            hidden = bool(self.task.wait_until(lambda: not self.task.in_team()[0], time_out=1.0))
        if hidden:
            self.task.in_liberation = True
            try:
                # [team] 云端等队伍界面回来的上限由 3s 放宽到 CLOUD_LIB2_TEAM_WAIT(界面一回来就返回, 不是固定多等), PC 不变
                self.task.wait_until(lambda: self.task.in_team()[0],
                                     time_out=self.CLOUD_LIB2_TEAM_WAIT if self.task.is_browser() else 3)
            finally:
                self.task.in_liberation = False
            cutscene = time.time() - release
        if cutscene < self.LIB_CUTSCENE_MIN:
            self.hold_aborts += 1
            self.logger.info(f'hold_liberation aborted after {release - start:.1f}s without a cut-scene '
                             f'(R ring at start {ring}, now {self.ring_label()}, abort {self.hold_aborts} of this turn)')
            return False
        # [team] 记下松键时刻, 供 post_lib_settle 用
        self.lib2_release_time = release
        self.add_freeze_duration(start, time.time() - start)
        # [team] run4: lib2 确实放出: 写汇总日志(带上是不是待放的那次), 清掉跨回合记录
        # [team] run7(只加日志): 汇总带上按住 R 到进过场的时长(release - start); 另写一行这次 lib2 距两位队友离场的时间
        self.log_blade_turn(True, start, ring, release - start)
        self.logger.info(f'hiyuki payoff timing: turn {self.turn_index}, liberation hold started with {timing} (freeze-adjusted)')
        self.clear_lib2_pending('liberation cast')
        self.blade_carry = 0
        self.logger.info(f'hold_liberation end {time.time() - start}')
        return True

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        if has_intro and current_char and current_char.char_name in {'char_linnai', 'char_lucilla'}:
            return SwitchPriority.MUST
        # [team] 固定轴 千咲→穗穗→绯雪: 穗穗离场一律直切绯雪(不论协奏读数, 云端可能漏读), 让烟岚ATK与延奏增伤覆盖大招窗口, 也避免穗穗与千咲来回切
        if current_char and current_char.char_name == 'char_suisui':
            return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)

