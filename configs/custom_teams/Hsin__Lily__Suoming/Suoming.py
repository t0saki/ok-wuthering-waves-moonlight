import time

import numpy as np

from src.Labels import Labels
from src.char.BaseChar import BaseChar, CharType, SwitchPriority, get_default_buff_time


class Suoming(BaseChar):
    FORTE_TIMEOUT = 15
    # [team] 云端辅助(非DPS)模式等回路E的上限: 模板在压缩画面下余量小(模拟 0.84~0.93 对阈值 0.8), 读不到时不白站 15 秒挤占莉莉的增益窗口; 回路条按游戏机制应保留到下次上场(未实测, 代码不校验)
    CLOUD_SUPPORT_FORTE_TIMEOUT = 8
    RESONANCE_HOLD_TIMEOUT = 6
    RESONANCE_READY_TIMEOUT = 8
    # [team] 解放冷却(秒): 每次放完后冷却数字都从 25.0 开始(实测 5/5). 距上次放完(扣除已记录的冻结)不足 25 秒就不补放, 挡住"冷却数字漏读被当成可用"
    LIBERATION_CD = 25
    # [team] 辅助模式每回合最多补放几次解放, 以及每次最多按多久(秒): 按了没进动画就算失败, 不沿用内置"图标还亮就一直按"的循环(上限 15 秒)
    LIB_RETRY_LIMIT = 2
    LIB_RETRY_PRESS_TIME = 0.6
    # [team] 补放时队伍界面至少消失这么久(秒)才算真的进了解放动画
    LIB_MIN_ANIMATION = 1.5
    # [team] 仅云端使用(只在云端录像上标定过, 补放解放在 PC 上不启用). R 图标外圈紫色能量环的颜色范围/取样框放大倍数/占比下限: 录像里能放的帧(满环)占比 0.10~0.74, 没有环的帧不超过 0.005. 长按回路E之后环会消失, 图标字形却还是白的(通用判定读成可用), 所以补放必须先看到环
    LIB_RING_COLOR = {'r': (120, 255), 'g': (60, 140), 'b': (170, 255)}
    LIB_RING_BOX_SCALE = 1.5
    LIB_RING_MIN_PERCENT = 0.08
    # [team] 紧挨图标正上方、同样大小的参照框里同色占比的上限: 紫色技能特效铺到图标背后时(录像里把无环的帧抬到 0.2)参照框也会变紫, 这种帧不算数
    LIB_RING_BACKGROUND_MAX = 0.02
    # [team] 本回合补放解放用的状态: 已尝试次数/连续满足条件的帧数/按冷却数字推算的最早可用时刻
    lib_attempts = 0
    lib_ready_polls = 0
    lib_cd_ready_at = 0.0
    # [team] 队伍栏小血条读数(仅云端启用, 只在云端 1920x1080 录像上标定过; PC 一律返回"读不到", 行为与之前相同). 与同队 Hsin.py 里的是同一套常量和读法(每个文件要能独立加载, 所以各放一份): 血条芯两行 y=288~289、上沿一行 y=287, x=1757~1834, 每个角色往下 132 像素; 填充段三通道都 >=170, 空槽三通道都 <=85 且上沿比芯亮 20 以上; 满血读数 0.974
    PARTY_HP_X = (1757, 1835)
    PARTY_HP_Y = (288, 290)
    PARTY_HP_EDGE_Y = 287
    PARTY_HP_SLOT_DY = 132
    PARTY_HP_FILL_MIN = 170
    PARTY_HP_TRACK_MAX = 85
    PARTY_HP_EDGE_OVER = 20
    PARTY_HP_VALID_MIN = 0.85
    PARTY_HP_FULL = 0.974
    # [team] 低血时血条不是白色而是红色的一小段(实测 18% 时还是白的, 14.8% 及以下是红的), 第3版初稿把红色列既不算填充也不算空槽, 活着的低血角色被读成 0(=阵亡). 现在没有白色填充时, 从最左两列起连续的红色列算填充: 画面是 BGR, 红通道 >= RED_MIN 且比绿通道高 RED_OVER 以上(实测红条 R 82~142、G 27~66; 阵亡后的空槽 141 帧里最左三列 R 不超过 69), 至少 2 列、不超过整条的 RED_MAX(红条只在低血时出现). 红条两端被压缩抹淡, 读数比真实血量低约 3 个百分点(6.9%→0.04, 9.6%→0.07, 14.8%→0.13), 只用来区分"空"和"低"
    PARTY_HP_RED_MIN = 80
    PARTY_HP_RED_OVER = 25
    PARTY_HP_RED_MAX = 0.25
    # [team] 读数不超过这个值按"阵亡"处理: 阵亡是全空的槽; 正好 1 血时(实测 16:01:02~16:01:09)也是全空, 画面上分不开. 其余的低血(实测 6.9% 起)是红色的一小段, 读成 0.04 以上, 不算阵亡
    PARTY_HP_DEAD = 0.02
    # [team] 低血线(占满血的比例), 这里只用来决定要不要下一帧复核
    PARTY_HP_LOW = 0.2
    # [team] 自己的血条上一次读得出时是不是"阵亡"读数; 血条暂时读不到时沿用它, 读到非空血就清掉. 三个文件都定义了这个属性, 队友之间互相读取
    hp_down = False
    # [team] 轴结构开关(三个文件里写同一个值): '4R' = 新结构(莉莉 → 锁暝R → 心①一形态打到 R1 就切 → 锁暝②回路E长按 → 心②白狐收尾放二段R → 莉莉); 'legacy' = 第3版的流程. 默认 'legacy'(理由见 Hsin.py 里同名开关的注释: 这个账号的录像里心放完 R1 后没有同奏白圈, 4R 拆不了回合; 第3版的修复也还没实跑过). 要试 4R 就把三个文件里的 'legacy' 都改成 '4R'; 三个文件不一致时整队按 legacy 走(见 team_4r). 4R 只在云端、辅助模式(Suoming DPS 关)下生效, PC 和 DPS 模式始终走旧流程
    TEAM_STRUCTURE = '4R'
    # [team] 三个文件的开关不一致时每场战斗只警告一次(见 team_4r); 战斗重置时清掉
    structure_warned = False
    # [team] 4R: 这场战斗里是否真的拆过回合(三个文件都有这个属性, 由心置位, 莉莉读取; 锁暝这里只是占位, 始终为假)
    team_split_seen = False
    # [team] 4R: 交接指定(三个文件都有这两个属性, 互相读取): 离场的人在按切人键前把 team_pin 设成下一个人的 char_name, 被指定的人在 get_switch_priority 里返回 MUST; 每回合开头清空, 超过 TEAM_PIN_WINDOW 秒失效
    TEAM_PIN_WINDOW = 12.0
    team_pin = ''
    team_pin_at = 0.0
    # [team] 4R: 心拆回合后这么久(秒)内进场算第二个回合(Suoming-2); 实测切人 0.5~2.9 秒
    SPLIT_HANDOFF_WINDOW = 8.0
    # [team] 4R: 回路E长按收尾后最多等这么久(秒)让协奏环读满再切人, 期间普攻. 依据(run4): 长按回路E的最后一击给 40 协奏, 而内置在最后一击落地前 0.2~0.5 秒就按了切人键, 5 次离场读数是 0.29/0.72/0.76/0.97/0.64; 其中 16:10:59 读到 0.76 之后 0.3 秒协奏就满了(框架在按键循环里补认了变奏), 16:15:40 读到 0.64 时最后一击(88058)在 0.2~0.6 秒后才落地. 等到读满再切, 心才拿得到变奏
    CONCERTO_WAIT = 1.5
    # [team] 第6版: 到点时协奏读数已经不低于 NEAR_FULL 就再普攻最多 EXTRA 秒等它读满. 依据(run6): 8 次正常的 Suoming-2 都在 0.3~0.7 秒内读满, 用不到; 23:43:03 那次到点读数 0.94, 无变奏切给心, 心空打 6.2 秒; 她下一次进场只普攻了 1.1 秒协奏就读满(23:43:12.8~14.0). 读数低于 NEAR_FULL 时不加等(差得多, 多打一秒也满不了)
    CONCERTO_NEAR_FULL = 0.85
    CONCERTO_WAIT_EXTRA = 1.2
    # [team] 第6版(仅 4R): 锁暝自己的低血线和让位上限. 血量读数低于 BENCH_HP_LOW 且另一个不在场的队友此刻切得上来、血量读数比她高时, 她返回 NO(带不带变奏都一样), 让那个人上场; 从第一次拒绝起最多 LOW_HP_BENCH_MAX 秒, 到点放行, 读回这条线以上之前不再拒绝. 另一个人切不上来(阵亡、梦乡封锁、读数不比她高)时不拒绝, 所以不会出现全员 NO. 依据(run6, 用本文件的 party_hp 读 23:42:49~23:43:20 的每一帧): 锁暝 0.93 → 0.79 → 0.54 → 0.41 → 0.28(画面 5314/17817), 之后带着 0.28 又被切上场两次, 23:43:16.626 挨一下 7271(满血的 0.41)剩 1 血, 读数 0.00, 随即阵亡; 那两次莉莉读数 0.80、心 0.45. 第3版的规则对她只有"读成空槽不切"一条, 低血线 0.2 也只给心用, 所以整段没有一行日志. 线定在 0.4: 低于它就扛不住录像里打在她身上最重的那一下
    BENCH_HP_LOW = 0.4
    LOW_HP_BENCH_MAX = 30.0
    low_hp_bench_since = 0.0
    low_hp_bench_spent = False
    # [team] 第6版(仅 4R): 自己血条上一次读得出的数值和时刻; 这一帧读不到时沿用 HP_MEMORY 秒内的那个值. 必须有这一条: 角色刚离场的约 1 秒里, 她的头像被切人冷却的暗色遮罩盖住(头像上显示 1.0、0.7、0.2 这样的数字), 血条上沿那一行变暗, 读法判成"读不到"(23:43:03.844、04.182、14.517、15.029 四帧锁暝那格都是 n/a, 前后帧都是 0.28). 害死她的那次选人(23:43:15.229, 莉莉睡着空进场 1 秒后离场)正好落在这段时间里. 离场期间血量只会因为莉莉的治疗而上升, 而莉莉进场 4~5 秒后才回血, 所以 3 秒内的旧读数不会偏低
    HP_MEMORY = 3.0
    hp_seen = -1.0
    hp_seen_at = 0.0
    # [team] 4R: 本回合是否长按过回路E(只在本队代码里用)
    forte_held = False

    def reset_state(self):
        super().reset_state()
        # [team] 战斗重置(重新读队伍)时清掉"上次读成空血"的记忆: 角色对象会跨战斗复用, 不清的话重置后血条读不到的那几帧(过场)会一直沿用上一场的结论返回 NO. 心的 reset_state 里本来就有这一句
        self.hp_down = False
        # [team] 开关不一致的警告每场战斗重新给一次
        self.structure_warned = False
        # [team] 第6版: 低血让位的计时和记下的血量读数不带进下一场
        self.low_hp_bench_since = 0.0
        self.low_hp_bench_spent = False
        self.hp_seen = -1.0
        self.hp_seen_at = 0.0

    def is_dps_config(self):
        return bool(self.task and self.task.char_config.get('Suoming DPS', False))

    def get_char_type(self):
        return CharType.MAIN_DPS if self.is_dps_config() else CharType.SUB_DPS

    def get_buff_time(self):
        if self.is_dps_config():
            return get_default_buff_time(CharType.MAIN_DPS)
        return super().get_buff_time()

    def do_perform(self):
        # Kit reference: https://ww.nanoka.cc/character/1312/
        # [team] 每回合重置补放解放的状态
        self.lib_attempts = 0
        self.lib_ready_polls = 0
        self.lib_cd_ready_at = 0.0
        # [team] 每回合开头清掉上一回合的交接指定; 4R(仅辅助模式)走 perform_4r, 其余(legacy、DPS 模式)原样走下面的旧流程
        self.team_pin = ''
        self.forte_held = False
        if self.team_4r() and not self.is_dps_config():
            return self.perform_4r()
        if self.has_intro:
            self.continues_normal_attack(duration=1.6)
        # [team] 云端: 无变奏回合不再空按 1 秒 r(云端实测 5 个回合各白按 1.0~1.2 秒, 一次都没放出来); 带变奏的回合和 PC 保持内置的 1 秒
        liberated = self.click_liberation(wait_if_cd_ready=1 if self.has_intro or not self.task.is_browser() else 0)
        dps = self.is_dps_config()
        # Support passes Unison; DPS consumes it with Rift Cleaver for Seal Master.
        if liberated and not dps:
            self.click_echo(time_out=0)
            return self.switch_next_char(free_intro=True)

        if liberated or self.has_intro:
            if not liberated:
                self.click_echo(time_out=0)
            if dps:
                self.click_resonance(send_click=False, time_out=1)
            # [team] 辅助模式等回路E期间解放补放成功: 和开头放出解放一样交接(声骸 + 同奏免费变奏)
            if self.perform_forte():
                self.click_echo(time_out=0)
                return self.switch_next_char(free_intro=True)
        else:
            self.continues_normal_attack(1.1)
        # [team] 云端+辅助模式: 离场前再确认一次解放, 能放就放, 同样带同奏免费变奏交给心; 第一帧不满足就立刻走, 不加等待. 能量环的颜色门槛只在云端画面上标定过, 所以 PC 不做
        if (not dps and self.task.is_browser() and self.liberation_ready_before_leave()
                and self.cast_liberation_bounded('before leaving')):
            self.click_echo(time_out=0)
            return self.switch_next_char(free_intro=True)
        self.switch_next_char()

    def team_4r(self) -> bool:
        # [team] 结构开关的唯一读取点(与 Hsin.py 里的是同一套规则). 4R 生效要同时满足: 本文件写的是 '4R'; 在云端(依据都只来自云端录像, PC 始终走 legacy); 三个队友的 TEAM_STRUCTURE 都是 '4R'. 只改了一两个文件时整队按 legacy 走并警告一次. 本文件是 'legacy' 时第一行就返回, 旧流程不多做任何事
        if self.TEAM_STRUCTURE != '4R' or not self.task.is_browser():
            return False
        for char in self.task.chars:
            if char is not None and getattr(char, 'TEAM_STRUCTURE', 'legacy') != '4R':
                if not self.structure_warned:
                    self.structure_warned = True
                    self.logger.warning(f'team structure mismatch: {self} has 4R but {char} has '
                                        f'{getattr(char, "TEAM_STRUCTURE", "legacy")}, running legacy; '
                                        f'set the same TEAM_STRUCTURE in Hsin.py, Lily.py and Suoming.py')
                return False
        return True

    def team_handoff(self, char_name):
        # [team] 4R: 指定下一个上场的人; 对方阵亡/低血拒绝时它自己返回 NO, 指定不生效, 选择器照常从其余人里选
        self.team_pin = char_name
        self.team_pin_at = time.time()

    def pinned_to_me(self, current_char) -> bool:
        # [team] 4R: 场上的人是否刚把下一个指定为自己
        return (self.team_4r() and current_char is not None
                and getattr(current_char, 'team_pin', '') == self.char_name
                and 0 <= time.time() - getattr(current_char, 'team_pin_at', 0.0) < self.TEAM_PIN_WINDOW)

    def handoff_source(self):
        # [team] 上一个离场的队友(离场时间最新的那个); 开场还没人离场过时返回 None
        source = None
        for char in self.task.chars:
            if char is None or char is self or char.last_switch_time <= 0:
                continue
            if source is None or char.last_switch_time > source.last_switch_time:
                source = char
        return source

    def log_team_turn(self, segment, turn_start, entered_with_intro, cast, exit_note):
        # [team] 4R: 每回合一行 INFO —— 段名、扣除已记录过场后的时长、墙钟时长、放了什么、离场时协奏读数(直接读画面, 不改角色记下的协奏值)、怎么离场
        self.logger.info(
            f'team_turn structure={self.TEAM_STRUCTURE} segment={segment} '
            f'dur={self.time_elapsed_accounting_for_freeze(turn_start):.1f}s wall={time.time() - turn_start:.1f}s '
            f'intro={entered_with_intro} cast={"+".join(cast) or "none"} con={self.task.get_current_con():.2f} '
            f'exit={exit_note}'
            # [team] 第6版: 三个人的队伍栏血量读数(按队伍位置 1/2/3, 读不到写 n/a)
            f' hp={self.hp_note()}')

    def hp_note(self) -> str:
        # [team] 第6版: 队伍栏三条血条此刻的读数, 用于日志; 顺手记下自己的读数(见 HP_MEMORY), 每回合离场前都会经过这里
        values = [self.party_hp_raw(index) for index in range(3)]
        if values[self.index] is not None:
            self.hp_seen = values[self.index]
            self.hp_seen_at = time.time()
        return '/'.join('n/a' if value is None else f'{value:.2f}' for value in values)

    def wait_concerto(self) -> bool:
        # [team] 4R: 长按回路E之后等协奏环读满(见 CONCERTO_WAIT), 期间普攻; 有界, 到点不管满没满都返回
        # [team] 第6版: 到点时读数不低于 CONCERTO_NEAR_FULL 就加等一次 CONCERTO_WAIT_EXTRA 秒(只加一次, 仍然有界); 结束时记一行 DEBUG, 加等过记 INFO
        start = time.time()
        limit = self.CONCERTO_WAIT
        near = -1.0
        while time.time() - start < limit:
            self.check_combat()
            if self.is_con_full():
                break
            self.click(interval=0.1)
            self.task.next_frame()
            if near < 0 and time.time() - start >= self.CONCERTO_WAIT:
                near = self.task.get_current_con()
                if near >= self.CONCERTO_NEAR_FULL:
                    limit = self.CONCERTO_WAIT + self.CONCERTO_WAIT_EXTRA
        full = bool(self.is_con_full())
        if near >= self.CONCERTO_NEAR_FULL:
            self.logger.info(f'Suoming concerto wait extended: read {near:.2f} at {self.CONCERTO_WAIT}s, '
                             f'full={full} after {time.time() - start:.1f}s')
        else:
            self.logger.debug(f'Suoming concerto wait: full={full} after {time.time() - start:.1f}s')
        return full

    def perform_4r(self):
        # [team] 4R 的锁暝回合(仅辅助模式). 两种回合, 进场时判定一次:
        # [team] Suoming-2: 心刚拆回合(R1 后带同奏切过来, 见 SPLIT_HANDOFF_WINDOW) —— 变奏普攻 1.6 秒 → 声骸 → 普攻到回路E亮(有上限) → 长按回路E(内置 hold_forte_resonance, 最后一击是她最大的一下) → 等协奏读满(最多 CONCERTO_WAIT 秒) → 指定心, 切人(协奏满了心就带变奏进场). 这个回合不碰解放: R 留给下一轮开头.
        # [team] Suoming-R: 其余情况(莉莉送进来、开场、心收尾后莉莉还在封锁) —— 与旧流程相同的先后: 变奏普攻 1.6 秒 → 解放, 放出就声骸 + 同奏免费变奏交给心; 没放出(能量不够)就是降级: 带变奏时照旧打回路E长按(期间和离场前仍会补放解放, 与旧流程相同), 之后多等协奏读满再按通用选择器切人; 无变奏时普攻 1.1 秒就走. 降级时心那边不拆回合(见 Hsin.split_entry), 所以这一轮与旧流程的差别只有"等协奏读满".
        # [team] 每条路径都只调用一次 switch_next_char; 所有等待都有上限(1.6 + 回路E上限 8/15 秒 + 长按内置上限 + CONCERTO_WAIT)
        turn_start = time.time()
        entered_with_intro = self.has_intro
        cast = []
        source = self.handoff_source()
        split_at = getattr(source, 'team_split_at', 0.0) if source is not None else 0.0
        second = (source is not None and source.char_name == Labels.char_hsin
                  and 0 <= time.time() - split_at < self.SPLIT_HANDOFF_WINDOW)
        segment = 'Suoming-2' if second else 'Suoming-R'
        if self.has_intro:
            self.continues_normal_attack(duration=1.6)
        if not second:
            liberated = self.click_liberation(wait_if_cd_ready=1 if self.has_intro or not self.task.is_browser() else 0)
            if liberated:
                cast.append('R')
                if self.click_echo(time_out=0):
                    cast.append('echo')
                self.team_handoff(Labels.char_hsin)
                self.log_team_turn(segment, turn_start, entered_with_intro, cast, 'to Hsin with the Unison intro')
                return self.switch_next_char(free_intro=True)
        if self.has_intro or second:
            if self.click_echo(time_out=0):
                cast.append('echo')
            # [team] Suoming-2 不在等回路E时盯解放(watch_liberation=False); Suoming-R 没放出R时照旧盯着, 补放成功就按同奏交接
            if self.perform_forte(watch_liberation=not second):
                cast.append('R(retry)')
                self.click_echo(time_out=0)
                self.team_handoff(Labels.char_hsin)
                self.log_team_turn(segment, turn_start, entered_with_intro, cast, 'to Hsin with the Unison intro')
                return self.switch_next_char(free_intro=True)
            if self.forte_held:
                cast.append('E-hold')
        else:
            self.continues_normal_attack(1.1)
        # [team] 离场前的解放确认只在 Suoming-R 做(与旧流程相同, 仅云端)
        if (not second and self.task.is_browser() and self.liberation_ready_before_leave()
                and self.cast_liberation_bounded('before leaving')):
            cast.append('R(retry)')
            self.click_echo(time_out=0)
            self.team_handoff(Labels.char_hsin)
            self.log_team_turn(segment, turn_start, entered_with_intro, cast, 'to Hsin with the Unison intro')
            return self.switch_next_char(free_intro=True)
        con_full = self.wait_concerto() if self.forte_held else bool(self.is_con_full())
        # [team] 没放出R的离场: 只有 Suoming-2(心刚拆回合)固定交给心; Suoming-R 没放出R时不管是谁送进来的都不指定, 交给通用选择器 —— 与旧流程相同. 审查指出初稿在"莉莉送进来、R没好"时也指定心, 这让看不到白圈(不拆)的 4R 与 legacy 多了一处没实测过的顺序差别; 现在不拆的 4R 里锁暝与 legacy 只差上面"等协奏读满"这一处
        pinned = second
        if pinned:
            self.team_handoff(Labels.char_hsin)
        self.log_team_turn(segment, turn_start, entered_with_intro, cast,
                           ('to Hsin' if pinned else 'generic selector')
                           + (' with an intro' if con_full else ' without an intro'))
        self.switch_next_char()

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # [team] 自己的队伍栏血条(仅云端读得到)读成空槽(阵亡)就是 NO, 免得框架往阵亡角色身上切人白等 10 秒; 红色的低血条算活着, 照常可切; 其余情况与内置相同(锁暝没有别的拒绝条件, 所以她活着时选择器永远有人可切). 读到低于低血线时会多取一帧复核
        hp = self.party_hp_checked(self.index)
        if hp is not None:
            self.hp_down = hp <= self.PARTY_HP_DEAD
        if self.hp_down:
            self.logger.info('Suoming party hp bar reads empty: not a switch target')
            return SwitchPriority.NO
        # [team] 第6版(仅 4R): 低血且有更健康的队友能上场时让位(见 BENCH_HP_LOW); 排在指定(MUST)前面, 所以莉莉睡着什么都没做就离场时也不会再把残血的锁暝点上来. 心拆回合前会先问这里(Hsin.split_after_r1): 返回 NO 时心不拆, 一个回合打完两个形态, 然后交给莉莉
        if self.team_4r():
            fresh = hp is not None
            if fresh:
                self.hp_seen = hp
                self.hp_seen_at = time.time()
            elif self.hp_seen >= 0 and 0 <= time.time() - self.hp_seen_at < self.HP_MEMORY:
                # [team] 这一帧读不到(刚离场, 头像上盖着切人冷却): 沿用几秒内的上一次读数(见 HP_MEMORY)
                hp = self.hp_seen
            if hp is not None:
                if hp >= self.BENCH_HP_LOW:
                    self.low_hp_bench_since = 0.0
                    self.low_hp_bench_spent = False
                elif self.low_hp_bench(current_char, has_intro, hp, fresh):
                    return SwitchPriority.NO
        # [team] 4R: 心拆回合时、以及这场战斗已经拆过回合之后莉莉离场时指定锁暝
        if self.pinned_to_me(current_char):
            return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def low_hp_bench(self, current_char, has_intro, hp, fresh) -> bool:
        # [team] 第6版: 低血时这一次要不要拒绝被切上场. 先在下一帧复核自己的血量(两帧都低才算, 取较高的那个; hp 是沿用的旧读数(fresh 为假)时, 下一帧仍读不到也算数, 读得出且不低就不拒绝); 再找"另一个不在场的队友": 她的血条读得出时必须比自己高(读成空槽就是阵亡, 自然不比自己高), 不在共享的满协奏治疗封锁里, 她自己的切入规则对这次切人返回的不是 NO —— 这样拒绝之后选择器一定还有人可选. 心和莉莉的切入规则都不会反过来问锁暝, 不会递归. 有界: 从第一次拒绝起最多 LOW_HP_BENCH_MAX 秒
        if self.low_hp_bench_spent:
            return False
        self.task.next_frame()
        again = self.party_hp(self.index)
        if again is None:
            if fresh:
                return False
        elif again >= self.BENCH_HP_LOW:
            return False
        else:
            hp = max(hp, again)
        other = None
        for char in self.task.chars:
            if char is not None and char is not self and char is not current_char:
                other = char
        if other is None:
            return False
        other_hp = self.party_hp(other.index)
        if other_hp is None:
            if getattr(other, 'hp_down', False):
                return False
        elif other_hp <= hp:
            return False
        if other.healer_full_con_switch_locked():
            return False
        if other.get_switch_priority(current_char=current_char, has_intro=has_intro) <= SwitchPriority.NO:
            return False
        now = time.time()
        if self.low_hp_bench_since == 0.0:
            self.low_hp_bench_since = now
        if now - self.low_hp_bench_since > self.LOW_HP_BENCH_MAX:
            self.low_hp_bench_spent = True
            self.logger.info(f'Suoming low hp bench ended after {self.LOW_HP_BENCH_MAX:.0f}s without a heal')
            return False
        self.logger.info(f'Suoming low hp {hp:.2f} (< {self.BENCH_HP_LOW}{"" if fresh else ", remembered read"}): '
                         f'{other} can take the field '
                         f'(hp {"n/a" if other_hp is None else f"{other_hp:.2f}"}, has_intro={has_intro}), '
                         f'not a switch target for now')
        return True

    def party_hp_raw(self, index):
        # [team] 读队伍栏第 index 个角色的小血条, 返回 0~1(按满血 0.974 归一), 读不到返回 None. 每一列要么是填充(白色; 低血时是最左边的一小段红色)要么是空槽, 两者合计不足 85%、填充不是从左起连续的一段、或整条全白(过场闪白)都算读不到
        if not self.task.is_browser():
            return None
        frame = self.task.frame
        if frame is None or len(frame.shape) != 3:
            return None
        height, width = frame.shape[:2]
        scale_x, scale_y = width / 1920, height / 1080
        left = int(round(self.PARTY_HP_X[0] * scale_x))
        right = int(round(self.PARTY_HP_X[1] * scale_x))
        top = int(round((self.PARTY_HP_Y[0] + self.PARTY_HP_SLOT_DY * index) * scale_y))
        bottom = max(top + 1, int(round((self.PARTY_HP_Y[1] + self.PARTY_HP_SLOT_DY * index) * scale_y)))
        edge_y = int(round((self.PARTY_HP_EDGE_Y + self.PARTY_HP_SLOT_DY * index) * scale_y))
        if right - left < 20 or right > width or bottom > height or edge_y >= top:
            return None
        core = frame[top:bottom, left:right, :3].astype(np.int16)
        edge = frame[edge_y:edge_y + 1, left:right, :3].astype(np.int16)
        fill = core.min(axis=(0, 2)) >= self.PARTY_HP_FILL_MIN
        track = ((core.max(axis=(0, 2)) <= self.PARTY_HP_TRACK_MAX)
                 & (edge.mean(axis=(0, 2)) - core.mean(axis=(0, 2)) >= self.PARTY_HP_EDGE_OVER))
        count = int(fill.shape[0])
        filled = int(fill.sum())
        # [team] 红色的低血条(见 PARTY_HP_RED_*): 没有白色填充、红色列从最左两列开始连成一段、其余仍是空槽时, 读数取这一段的右端; 不满足就按下面原来的规则读(过场里整片偏红的画面因此仍是"读不到")
        if filled == 0:
            red = ((core[..., 2].min(axis=0) >= self.PARTY_HP_RED_MIN)
                   & ((core[..., 2] - core[..., 1]).min(axis=0) >= self.PARTY_HP_RED_OVER))
            if red[:2].any():
                first = int(np.argmax(red))
                red_end = first + (count - first if red[first:].all() else int(np.argmin(red[first:])))
                if (red_end - first >= 2 and red_end <= count * self.PARTY_HP_RED_MAX
                        and int(red[red_end:].sum()) <= 2
                        and (red_end + int(track[red_end:].sum())) / count >= self.PARTY_HP_VALID_MIN):
                    return min(1.0, red_end / count / self.PARTY_HP_FULL)
        if filled == count or (filled + int(track.sum())) / count < self.PARTY_HP_VALID_MIN:
            return None
        first_track = int(np.argmax(track)) if track.any() else count
        if int(fill[first_track:].sum()) > 2:
            return None
        return min(1.0, filled / count / self.PARTY_HP_FULL)

    def party_hp(self, index):
        # [team] 在 party_hp_raw 上加一道保险: 读成"空血"时, 另外两条里至少要有一条读得出且不是空血, 否则当作读不到(三条全空多半不是血条)
        value = self.party_hp_raw(index)
        if value is None or value > self.PARTY_HP_DEAD:
            return value
        for other in range(3):
            if other != index:
                other_value = self.party_hp_raw(other)
                if other_value is not None and other_value > self.PARTY_HP_DEAD:
                    return value
        return None

    def party_hp_checked(self, index):
        # [team] 读到低于低血线时下一帧再读一次, 两帧都读得出才算数, 取较高的那个; 不凭单帧决定"不切她"
        value = self.party_hp(index)
        if value is None or value >= self.PARTY_HP_LOW:
            return value
        self.task.next_frame()
        again = self.party_hp(index)
        if again is None:
            return None
        return max(value, again)

    def forte_available(self):
        return bool(self.task.find_one(Labels.suoming_forte_e))

    def liberation_ring_lit(self):
        # [team] R 图标外圈的紫色能量环是否在: 只用颜色占比, 不新增模板
        box = self.task.get_box_by_name('box_liberation').scale(self.LIB_RING_BOX_SCALE)
        box.name = 'suoming_lib_ring'
        if self.task.calculate_color_percentage(self.LIB_RING_COLOR, box) < self.LIB_RING_MIN_PERCENT:
            return False
        reference = box.copy(y_offset=-box.height, name='suoming_lib_ring_ref')
        return self.task.calculate_color_percentage(self.LIB_RING_COLOR, reference) <= self.LIB_RING_BACKGROUND_MAX

    def liberation_poll(self):
        # [team] 当前这一帧解放是否真的能放. 条件全部满足才算: 距上次放完够一个冷却、能量环在、冷却数字推算已到点(读到一次数字就记下最早可用时刻, 之后几帧漏读也不会被骗)、通用判定可用、队伍界面可见
        if not self.task.use_liberation or self.lib_attempts >= self.LIB_RETRY_LIMIT:
            return False
        if self.time_elapsed_accounting_for_freeze(self.last_liberation) < self.LIBERATION_CD:
            return False
        if not self.liberation_ring_lit():
            return False
        now = time.time()
        cd = self.task.get_cd('liberation')
        if cd > 0.2:
            self.lib_cd_ready_at = now + cd
        if now < self.lib_cd_ready_at:
            return False
        return bool(self.liberation_available()) and bool(self.task.in_team()[0])

    def liberation_castable(self):
        # [team] 连续两帧都满足才算数, 不凭单帧做决定
        if self.liberation_poll():
            self.lib_ready_polls += 1
        else:
            self.lib_ready_polls = 0
        return self.lib_ready_polls >= 2

    def liberation_ready_before_leave(self):
        # [team] 离场前的一次性确认: 第一帧不满足直接返回(不拖慢离场), 满足再多看一帧
        self.lib_ready_polls = 0
        self.liberation_castable()
        if self.lib_ready_polls == 0:
            return False
        self.task.next_frame()
        return self.liberation_castable()

    def forte_or_liberation(self):
        # [team] 等回路E时顺带盯着解放; 同一帧两者都成立时解放优先(与回合开头"先放R"一致)
        if self.liberation_castable():
            return 'liberation'
        return self.forte_available()

    def cast_liberation_bounded(self, where):
        # [team] 有界地补放一次解放: 最多按 LIB_RETRY_PRESS_TIME 秒, 再多等 0.3 秒看动画(云端画面有延迟); 按过键之后队伍界面消失(进动画)才交给内置 click_liberation 收尾(等动画结束、记冻结时间和使用时间)
        self.lib_attempts += 1
        self.lib_ready_polls = 0
        start = time.time()
        last_send = 0
        while time.time() - start < self.LIB_RETRY_PRESS_TIME + 0.3:
            # [team] 至少按过一次键才认"界面消失 = 进动画"; 还没按键就消失只是界面被遮, 不算
            if last_send > 0 and not self.task.in_team()[0]:
                previous_liberation = self.last_liberation
                animation_start = time.time()
                self.task.in_liberation = True
                cast = bool(self.click_liberation(wait_if_cd_ready=0))
                animation = time.time() - animation_start
                # [team] 界面消失不足 LIB_MIN_ANIMATION 秒不是解放动画(实测 6 次都是 4.95~5.04 秒), 只是界面闪了一下: 不算放出, 撤回内置刚记下的使用时间(否则心会把随后的切人当成同奏变奏), 也不带免费变奏离场
                if cast and animation < self.LIB_MIN_ANIMATION:
                    cast = False
                if not cast:
                    self.last_liberation = previous_liberation
                self.logger.info(f'Suoming liberation retry {where}, attempt {self.lib_attempts}: '
                                 f'cast={cast}, animation={animation:.2f}s')
                return cast
            now = time.time()
            if now - start < self.LIB_RETRY_PRESS_TIME and now - last_send > 0.1:
                self.send_liberation_key()
                last_send = now
            self.task.next_frame()
        self.logger.info(f'Suoming liberation retry had no effect {where}, attempt {self.lib_attempts}')
        return False

    def perform_forte(self, watch_liberation=True):
        # [team] 仅云端+辅助模式缩短等待; PC 与 DPS 模式保持内置 15 秒
        time_out = self.FORTE_TIMEOUT
        if self.task.is_browser() and not self.is_dps_config():
            time_out = self.CLOUD_SUPPORT_FORTE_TIMEOUT
        # [team] 等回路E时补放解放只在云端+辅助模式做(能量环颜色门槛只在云端画面上标定过); DPS 模式和 PC 走内置的等待. watch_liberation=False(4R 的 Suoming-2)时也走内置的等待, 不碰解放; 旧流程调用时不传这个参数, 行为不变
        if self.is_dps_config() or not self.task.is_browser() or not watch_liberation:
            ready = self.continues_click_until(self.forte_available, time_out=time_out)
        else:
            # [team] 云端+辅助模式: 等回路E的同时盯着解放. 依据较强的是 04:55:37: 进场时能量差一点, 之后解放亮了约 2 秒没人按, 接着被长按回路E把能量环清空, 心因此没拿到同奏变奏. 04:59:15 那次只算可能受益: 开头内置在同样的信号(环亮、可用、无冷却数字)下按过 r 没反应, 原因不明, 补按能不能放出来不确定, 代价上限是 2 次各 0.9 秒. 这里一旦能放就补放并返回 True; 补放失败继续等回路E, 总时长仍受 time_out 限制
            start = time.time()
            ready = False
            while time.time() - start < time_out:
                ready = self.task.wait_until(
                    self.forte_or_liberation, time_out=time_out - (time.time() - start), settle_time=0,
                    pre_action=self.check_combat, post_action=lambda: self.click(interval=0.1))
                if ready != 'liberation':
                    break
                if self.cast_liberation_bounded('while waiting for forte E'):
                    return True
                ready = False
        # [team] 辅助模式下回路E始终没亮就直接交还场地: 内置此时不会按任何键, 只空等约3秒(E冷却中时最多再等8秒); 跳过的收尾声骸在进场时已 click_echo(time_out=0) 放过
        if not ready and not self.is_dps_config():
            self.logger.info('Suoming forte E not ready in time, skip the hold and hand the field back')
            return False
        # [team] 记下本回合长按过回路E(4R 用它决定要不要等协奏)
        self.forte_held = True
        self.hold_forte_resonance()
        return False

    def hold_forte_resonance(self):
        key = self.get_resonance_key()
        start = time.time()
        down = False
        try:
            self.check_combat()
            while (self.time_elapsed_accounting_for_freeze(start) < self.RESONANCE_HOLD_TIMEOUT
                   and self.forte_available()):
                if down:
                    self.task.send_key_up(key)
                    self.sleep(0.1)
                self.task.send_key_down(key)
                down = True
                self.sleep(2)
            self.sleep(3)
            self.task.wait_until(self.resonance_available, time_out=self.RESONANCE_READY_TIMEOUT,
                                 pre_action=self.check_combat)
        finally:
            self.task.send_key_up(key)
        self.click_echo()
        self.sleep(0.01)
