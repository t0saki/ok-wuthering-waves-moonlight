import time

import numpy as np

from src.Labels import Labels
from src.char.BaseChar import BaseChar, SwitchPriority


class Lily(BaseChar):
    """Finish the heavy channel and build Concerto before entering Slumberland."""

    FORTE_TIMEOUT = 10
    HEAVY_START_TIMEOUT = 2
    HEAVY_TIMEOUT = 6
    CONCERTO_TIMEOUT = 3
    # A hold that starts inside the animation of the skill that filled Dream
    # Perfume is swallowed. After a failed start, look this long for the forte
    # prompt, and press again after a short gap if it is still up.
    HEAVY_RETRY_CHECK = 0.3
    HEAVY_RETRY_GAP = 0.05
    # Lily alternates between two heavy forms that share Dream Perfume: only
    # the Nightmare form displays Labels.lily_heavy, while the Fairytale form
    # consumes the forte prompt without showing that icon. Confirming the
    # prompt disappeared while Lily stays on field detects the alternate form.
    HEAVY_PROMPT_GONE_SETTLE = 0.4
    HEAVY_ALT_HOLD = 4.6
    # Slumberland lasts 50s and hides her normal attack, Resonance Skill and
    # Echo, so on a plain switch-in she cannot act.
    SLUMBERLAND_DURATION = 50
    # The same cast grants Cradle Lullaby for 25s. Bringing Lily back in
    # removes it and its Dream Aroma stacks, so even an Intro is refused for
    # that long. Her Intro ends Slumberland, so after that an Intro is the
    # way back in. Set it to 0 to take Intros right after the cast.
    SLUMBERLAND_INTRO_LOCKOUT = 25
    # Finding her asleep does not tell how long she has been that way: it may
    # be the tail end of the state. A sighting therefore holds the selector
    # off only briefly instead of for the whole duration.
    SLUMBERLAND_SIGHTING_BLOCK = 10
    # [team] 云端: 梦乡"结束"键模板很小, 离线模拟(对模板源图缩放+压缩, 非真实云端画面实测)下自匹配会掉到 0.70~0.81(低于内置 0.8), 而它与清醒画面的互匹配只有 0.30 以下, 放到 0.6 仍有余量; 需以云端日志复核
    CLOUD_SLUMBERLAND_THRESHOLD = 0.6
    # [team] 云端: 无变奏切入只能等梦乡自然结束. 实测施放后扣除已记录冻结 57.8 秒(墙钟 66.3 秒)时她还在睡(H2、长按回路E 的停顿没被记录), 所以在内置 50 秒上再留 10 秒. 带变奏的切入不加任何额外封锁, 仍按内置 25 秒起放行: 实测 5 次都在施放后 41~50 秒带变奏切回并叫醒了她
    SLUMBERLAND_PLAIN_MARGIN = 10
    # [team] 云端: 解放图标的"白色像素"判定约每 4 帧漏 1 帧(回放里图标模板一直 0.82~0.95), 单帧漏判会让这一轮不放梦乡; 判定和施放都给最多这么久(秒)的重试时间
    CLOUD_LIBERATION_WAIT = 1.0
    # [team] 云端: 解放判为"未就绪"时, 补协奏的上限从 3 秒缩到这么久(莉莉的协奏环在云端基本读不到满, 3 秒总是耗尽), 随后再试一次解放(最多等 0.5 秒)
    CLOUD_NOT_READY_CONCERTO_TIMEOUT = 1.5
    CLOUD_NOT_READY_LIBERATION_WAIT = 0.5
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
    # [team] 低血线(占满血的比例)
    PARTY_HP_LOW = 0.2
    # [team] 自己的血条上一次读得出时是不是"阵亡"读数; 血条暂时读不到时沿用它, 读到非空血就清掉. 三个文件都定义了这个属性, 队友之间互相读取
    hp_down = False
    # [team] 轴结构开关(三个文件里写同一个值): '4R' = 新结构(莉莉 → 锁暝R → 心①一形态打到 R1 就切 → 锁暝②回路E长按 → 心②白狐收尾放二段R → 莉莉); 'legacy' = 第3版的流程. 默认 'legacy'(理由见 Hsin.py 里同名开关的注释: 这个账号的录像里心放完 R1 后没有同奏白圈, 4R 拆不了回合; 第3版的修复也还没实跑过). 要试 4R 就把三个文件里的 'legacy' 都改成 '4R'; 三个文件不一致时整队按 legacy 走(见 team_4r); 4R 只在云端生效. 莉莉自己的回合内容两种结构下完全相同, 4R 只多两件事, 而且都要等这场战斗里真的拆过回合之后才生效: 离场固定交给锁暝; 心在拆回合后的收尾回合指定莉莉时(封锁放行的前提下)返回 MUST
    TEAM_STRUCTURE = '4R'
    # [team] 三个文件的开关不一致时每场战斗只警告一次(见 team_4r); 战斗重置时清掉
    structure_warned = False
    # [team] 4R: 这场战斗里是否真的拆过回合(三个文件都有这个属性, 由心置位, 莉莉读取; 莉莉这里只是占位, 始终为假)
    team_split_seen = False
    # [team] 4R: 交接指定(三个文件都有这两个属性, 互相读取): 离场的人在按切人键前把 team_pin 设成下一个人的 char_name, 被指定的人在 get_switch_priority 里返回 MUST; 每回合开头清空, 超过 TEAM_PIN_WINDOW 秒失效
    TEAM_PIN_WINDOW = 12.0
    team_pin = ''
    team_pin_at = 0.0
    slumberland_start = 0.0
    slumberland_block = SLUMBERLAND_DURATION
    # [team] 上一次施放梦乡结束的时刻(墙钟); 0 表示没有在计时
    slumberland_cast_at = 0.0
    # [team] 云端: "带变奏"切进来却发现她还在睡时, 到这个时刻(墙钟)之前不再接变奏; 0 表示没有在拦
    slumberland_intro_hold_until = 0.0

    def reset_state(self):
        super().reset_state()
        # [team] 战斗重置(重新读队伍)时清掉"上次读成空血"的记忆: 角色对象会跨战斗复用, 不清的话重置后血条读不到的那几帧(过场)会一直沿用上一场的结论返回 NO. 心的 reset_state 里本来就有这一句
        self.hp_down = False
        # [team] 开关不一致的警告每场战斗重新给一次
        self.structure_warned = False

    def skip_combat_check(self):
        # Slumberland cannot lock on normally. Keep the short handoff alive
        # while its visible End control is present; switching restores checks.
        return self.in_slumberland()

    def do_perform(self):
        # Kit: https://ww.nanoka.cc/character/1512/ (E: 13s, Liberation: 25s).
        # [team] 记下这次是不是按"带变奏"切进来的(switch_next_char 会清掉 has_intro)
        entered_with_intro = self.has_intro
        # [team] 4R: 每回合开头清掉上一回合的交接指定; 下面三个量只用于回合结束时那一行日志
        self.team_pin = ''
        turn_start = time.time()
        heavy_done = False
        liberated = False
        if self.has_intro:
            self.continues_normal_attack(0.8)
        # [team] 梦乡判定只做一次, 结果留给下面"带变奏却没醒"的处理; 分支条件与内置相同
        asleep = self.in_slumberland()
        if not asleep:
            if self.slumberland_block_active():
                # Seen awake on field: the state is over, so stop avoiding her.
                self.slumberland_start = 0.0
                self.logger.info('Lily awake on field, Slumberland block cleared')
            # [team] 醒着站在场上说明梦乡已结束, 两个云端计时一并清掉
            self.slumberland_cast_at = 0.0
            self.slumberland_intro_hold_until = 0.0
            self.click_echo(time_out=0)
            self.build_forte()
            if self.is_mouse_forte_full() or self.is_forte_full():
                # [team] 记下重击收尾是否完成(只用于日志)
                heavy_done = bool(self.perform_heavy())
            # [team] 云端不凭单帧判定解放是否可用(见 liberation_ready); PC 仍是内置的单帧判定
            can_liberate = self.task.use_liberation and self.liberation_ready(self.CLOUD_LIBERATION_WAIT)
            if not can_liberate:
                # Tells a drained Liberation apart from one that was not read.
                self.logger.info('Lily Liberation is ' +
                                 ('off' if not self.task.use_liberation else 'not ready'))
            # [team] 云端且解放未就绪: 补协奏上限缩短, 之后再试一次解放; 其余情况(PC、解放可用、设置里关了解放)与内置相同
            if can_liberate or not self.task.is_browser() or not self.task.use_liberation:
                self.fill_concerto(0.8 if can_liberate else 1)
            else:
                self.fill_concerto(1, self.CLOUD_NOT_READY_CONCERTO_TIMEOUT)
            # Slumberland hides E/echo/normal attacks. Enter it only after the
            # heavy finisher, then pass the healing and Outro buffs to the team.
            # [team] 云端在限时内逐帧重试施放(05:01:10 就是单帧漏判, 整轮没放梦乡); PC 仍是内置的一次 click_liberation
            liberated = self.cast_slumberland(
                self.CLOUD_LIBERATION_WAIT if can_liberate else self.CLOUD_NOT_READY_LIBERATION_WAIT)
            if liberated:
                self.arm_slumberland_block(self.SLUMBERLAND_DURATION)
                # [team] 记下施放结束的时刻, 供云端"无变奏多等 10 秒"的封锁使用
                self.slumberland_cast_at = time.time()
            if can_liberate and not liberated:
                self.fill_concerto()
        elif not self.slumberland_block_active():
            # Found asleep with no window running: this object never saw the
            # cast. Keep the selector off her briefly, then look again.
            self.arm_slumberland_block(self.SLUMBERLAND_SIGHTING_BLOCK)
        # [team] 云端: 日志记为"带变奏"切进来, 她却还在睡(实测 04:57:25: 锁暝的协奏环在切人前后都是满的, 那次变奏看来没有真的发生), 这种切入叫不醒她; 接下来 10 秒不再接变奏, 免得连着白跑. 内置只在没有封锁在跑时才记 10 秒, 施放后的 50 秒封锁还在跑时(变奏 25 秒起就放行)拦不住
        if asleep and entered_with_intro and self.task.is_browser():
            self.slumberland_intro_hold_until = time.time() + self.SLUMBERLAND_SIGHTING_BLOCK
            self.logger.info(f'Lily still asleep after an intro switch-in, no intro switch-ins for '
                             f'{self.SLUMBERLAND_SIGHTING_BLOCK}s')
        # [team] 4R: 这场战斗里心真的拆过回合(team_split_seen)之后, 莉莉离场固定交给锁暝(她要先放R开同奏); 锁暝阵亡时她返回 NO, 选择器自己落到心. 还没拆过时不指定, 走通用选择器, 与 legacy 相同: 通用选择器在锁暝的增益还在时会把莉莉的变奏直接给心(run4 16:14:02 莉莉→心, 那一轮心 20.1 秒打掉 21.7%), 初稿一律指定锁暝会把这种顺序也改掉. 再记一行回合日志. legacy 下这一段不执行
        if self.team_4r():
            split_seen = self.team_split_active()
            if split_seen:
                self.team_pin = Labels.char_suoming
                self.team_pin_at = time.time()
            self.logger.info(
                f'team_turn structure={self.TEAM_STRUCTURE} segment=Lily '
                f'dur={self.time_elapsed_accounting_for_freeze(turn_start):.1f}s wall={time.time() - turn_start:.1f}s '
                f'intro={entered_with_intro} asleep={asleep} cast='
                f'{"heavy-finisher" if heavy_done else "no-heavy"}+{"R-Slumberland" if liberated else "no-R"} '
                f'exit={"to Suoming" if split_seen else "generic selector"}')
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

    def team_split_active(self) -> bool:
        # [team] 4R: 这场战斗里心是否真的拆过回合(读队友的 team_split_seen, 由心在拆回合时置位、战斗重置时清掉)
        for char in self.task.chars:
            if char is not None and char is not self and getattr(char, 'team_split_seen', False):
                return True
        return False

    def pinned_to_me(self, current_char) -> bool:
        # [team] 4R: 场上的人是否刚把下一个指定为自己
        return (self.team_4r() and current_char is not None
                and getattr(current_char, 'team_pin', '') == self.char_name
                and 0 <= time.time() - getattr(current_char, 'team_pin_at', 0.0) < self.TEAM_PIN_WINDOW)

    def team_lock_remaining(self, has_intro) -> float:
        # [team] 4R: 梦乡的各道封锁(与 get_switch_priority 里用的是同一组计时)还要多久才放行这种切入, 0 表示现在就放行. 只读, 不改任何状态; 心打完白狐收尾后用它决定要不要在场上多打几秒等莉莉(见 Hsin.wait_for_lily). 阵亡、共享的满协奏治疗封锁不在这里算
        remaining = 0.0
        if self.slumberland_block_active():
            elapsed = self.time_elapsed_accounting_for_freeze(self.slumberland_start)
            limit = min(self.SLUMBERLAND_INTRO_LOCKOUT, self.slumberland_block) if has_intro else self.slumberland_block
            remaining = max(remaining, limit - elapsed)
        if self.task.is_browser():
            if has_intro:
                remaining = max(remaining, self.slumberland_intro_hold_until - time.time())
            elif self.slumberland_cast_at > 0:
                remaining = max(remaining, self.SLUMBERLAND_DURATION + self.SLUMBERLAND_PLAIN_MARGIN
                                - self.time_elapsed_accounting_for_freeze(self.slumberland_cast_at))
        return max(0.0, remaining)

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # The selector drops NO targets, so it stops visiting a Lily who
        # cannot act. Her Intro ends Slumberland, so an Intro is let through
        # once Cradle Lullaby has lapsed.
        # [team] 先看自己的队伍栏血条(仅云端读得到): 读成空槽(阵亡)就是 NO, 免得框架往阵亡角色身上切人白等 10 秒. 红色的低血条算活着(见 PARTY_HP_RED_*): 莉莉下场后不掉血也回不了血, 初稿把红条读成阵亡, 她带着红血下场就再也切不回来, 全队没了治疗. 读到低于低血线时会多取一帧复核(有人低血时选人多花一两帧)
        hp = self.party_hp_checked(self.index)
        if hp is not None:
            self.hp_down = hp <= self.PARTY_HP_DEAD
        if self.hp_down:
            self.logger.info('Lily party hp bar reads empty: not a switch target')
            return SwitchPriority.NO
        # [team] 云端先过两道补充封锁(见 slumberland_cast_locked), 再走内置的三道保护(50 秒无变奏封锁、25 秒变奏封锁、看到在睡的 10 秒封锁); PC 只有内置这三道. 另一个队友读成阵亡时(场上的人只剩莉莉可换)这些封锁全部放行, 保证"两人存活时不会出现全员 NO": 带变奏切进来会叫醒她, 无变奏切进来她若还在睡只会立刻把场地交回去
        if self.teammate_down(current_char):
            self.logger.info('Lily: a teammate reads as down, Slumberland lockouts waived')
        else:
            if self.slumberland_cast_locked(has_intro):
                return SwitchPriority.NO
            if self.slumberland_block_active() and (
                    not has_intro
                    or self.time_elapsed_accounting_for_freeze(self.slumberland_start)
                    < self.SLUMBERLAND_INTRO_LOCKOUT):
                return SwitchPriority.NO
        # [team] 场上是心且她的血量低于低血线: 能上场的莉莉返回 HIGH, 抢在锁暝前面接手(莉莉进场约 4~5 秒时给全队回约一半血, 实测 0.40→0.91、0.27→0.80、0.24→0.77). 共享的 16 秒满协奏治疗封锁仍由选择器把关
        if self.main_dps_low(current_char):
            self.logger.info('Lily: Hsin is low on hp, take the field first')
            return SwitchPriority.HIGH
        # [team] 4R: 心在拆回合之后的收尾回合(Hsin-2)打完白狐阶段后指定莉莉(回到循环开头); 没拆的回合心不指定. 排在阵亡和梦乡封锁之后: 封锁没放行时上面已经返回 NO, 选择器改选锁暝
        if self.pinned_to_me(current_char):
            return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)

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

    def teammate_down(self, current_char) -> bool:
        # [team] 除了自己和场上那个人之外的队友是否读成阵亡; 她的血条这一帧读不到时沿用她自己记下的 hp_down
        for char in self.task.chars:
            if char is None or char is self or char is current_char:
                continue
            hp = self.party_hp_checked(char.index)
            if hp is None:
                if getattr(char, 'hp_down', False):
                    return True
            elif hp <= self.PARTY_HP_DEAD:
                return True
        return False

    def main_dps_low(self, current_char) -> bool:
        # [team] 场上的人是不是心、并且她的血条(连续两帧)低于低血线; 在场的人读成空血说明只剩 1 血, 同样算低血
        if current_char is None or current_char.char_name != Labels.char_hsin:
            return False
        hp = self.party_hp_checked(current_char.index)
        return hp is not None and hp < self.PARTY_HP_LOW

    def switch_next_char(self, post_action=None, free_intro=False, target_low_con=False):
        # The End control is not on screen yet when the cast's animation ends,
        # so skip_combat_check() does not cover this hand-off. The combat check
        # before the switch key would find no lock and no health bar, then spend
        # its whole retarget timeout middle-clicking while she sleeps. She
        # cannot act either way: hand off first, and let the incoming
        # Resonator's own check decide whether the fight is over.
        if not self.slumberland_block_active():
            return super().switch_next_char(post_action=post_action, free_intro=free_intro,
                                            target_low_con=target_low_con)
        previous = getattr(self.task, 'skip_combat_check', False)
        self.task.skip_combat_check = True
        try:
            return super().switch_next_char(post_action=post_action, free_intro=free_intro,
                                            target_low_con=target_low_con)
        finally:
            self.task.skip_combat_check = previous

    def on_combat_end(self, chars):
        # If combat ends while Lily is still on field asleep (for example when
        # her Liberation killed the last enemy), switch to a teammate who can
        # walk to Echo drops instead of leaving her stuck on field.
        if self.slumberland_block_active() or self.in_slumberland():
            self.switch_other_char()

    def slumberland_block_active(self):
        return (self.slumberland_start > 0
                and self.time_elapsed_accounting_for_freeze(self.slumberland_start)
                < self.slumberland_block)

    def arm_slumberland_block(self, duration):
        # Time-stops must not use the window up, so it runs on the freeze-
        # adjusted clock.
        self.slumberland_start = time.time()
        self.slumberland_block = duration
        self.logger.info(f'Lily Slumberland: no switch-ins for {duration}s')

    def slumberland_cast_locked(self, has_intro):
        # [team] 仅云端的两道补充封锁, PC 恒为 False(与内置一致). 带变奏: 只有刚发现"带变奏切入没叫醒她"之后的 10 秒内拒绝, 平时不拦(内置 25 秒起放行, 实测 41~50 秒切回 5 次全部叫醒). 无变奏: 施放后冻结修正 SLUMBERLAND_DURATION + SLUMBERLAND_PLAIN_MARGIN 秒内拒绝. 两道都有限时, 到点自动解除; 醒着上场时在 do_perform 里清零
        if not self.task.is_browser():
            return False
        if has_intro:
            return time.time() < self.slumberland_intro_hold_until
        return (self.slumberland_cast_at > 0
                and self.time_elapsed_accounting_for_freeze(self.slumberland_cast_at)
                < self.SLUMBERLAND_DURATION + self.SLUMBERLAND_PLAIN_MARGIN)

    def liberation_ready(self, time_out):
        # [team] 云端: 等解放连续 0.1 秒可用(最多 time_out 秒, 期间继续普攻), 过滤单帧漏判; 冷却数字读得到(真在冷却)就不等. PC 保持内置的单帧判定
        if not self.task.is_browser() or self.has_cd('liberation'):
            return self.liberation_available()
        return bool(self.task.wait_until(
            self.liberation_available, time_out=time_out, settle_time=0.1,
            pre_action=self.check_combat, post_action=lambda: self.click(interval=0.1)))

    def cast_slumberland(self, time_out):
        # [team] 云端: 在 time_out 秒内逐帧看解放, 哪一帧可用就在那一帧交给内置 click_liberation(它在同一帧上再判一次, 不会正好撞上漏判的那一帧); 没放出来就继续普攻再试, 到点为止. PC 或设置里关了解放时保持内置的一次 click_liberation
        if not self.task.is_browser() or not self.task.use_liberation:
            return self.click_liberation(wait_if_cd_ready=0, click_f=False)
        start = time.time()
        while time.time() - start < time_out:
            self.check_combat()
            if self.liberation_available() and self.click_liberation(wait_if_cd_ready=0, click_f=False):
                return True
            self.click(interval=0.1)
            self.task.next_frame()
        return False

    def fill_concerto(self, target=1, time_out=None):
        # Liberation supplies the last 20 Concerto. Without it, finish the ring
        # with E/normals before Sillage's six-second Outro window expires.
        start = time.time()
        # [team] 可选的上限(秒); 不传就是内置的 CONCERTO_TIMEOUT
        if time_out is None:
            time_out = self.CONCERTO_TIMEOUT
        while self.time_elapsed_accounting_for_freeze(start) < time_out:
            self.cycle_start()
            if self.get_current_con() >= target:
                return True
            if not self.click_resonance(send_click=False, time_out=0.8)[0]:
                self.click(interval=0.1)
            self.cycle_sleep()
        self.logger.warning(f'Lily Concerto top-up timed out: target={target}')
        return False

    def build_forte(self):
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < self.FORTE_TIMEOUT:
            self.cycle_start()
            if self.is_mouse_forte_full() or self.is_forte_full():
                return True
            if not self.click_resonance(send_click=False, time_out=0.8)[0]:
                self.click(interval=0.1)
            self.cycle_sleep()
        self.logger.warning('Lily Dream Perfume did not fill before timeout')
        return False

    def heavy_in_progress(self):
        # Ready and channeling share the same inner flower. The generic full
        # gauge prompt disappears when Dream Perfume has actually been consumed.
        return (not self.is_mouse_forte_full()
                and bool(self.task.find_one(Labels.lily_heavy, threshold=0.8)))

    def in_slumberland(self):
        # [team] 仅云端放宽: 漏检梦乡会让莉莉空站 10 秒攒回路, 且解放模板对"结束"键的互匹配(同为离线模拟值)高达 0.75~0.79, 有按掉梦乡的风险
        threshold = self.CLOUD_SLUMBERLAND_THRESHOLD if self.task.is_browser() else 0.8
        return bool(self.task.find_one(Labels.lily_slumberland, threshold=threshold))

    def liberation_available(self, check_color=True):
        # Slumberland's Liberation button ends the state instead of casting it.
        return (not self.in_slumberland()
                and bool(self.task.find_one(Labels.lily_liberation, threshold=0.8))
                and super().liberation_available(check_color=check_color))

    def on_field(self):
        in_team, current, _ = self.task.in_team()
        return bool(in_team) and current == self.index

    def heavy_still_ready(self):
        # Another Resonator's forte prompt looks the same, so also require the
        # party frame to show Lily as the active one.
        return bool(self.is_mouse_forte_full()) and self.on_field()

    def perform_heavy(self):
        self.check_combat()
        held = False
        mode = None
        finished = False

        def wait_heavy_start():
            gone_since = [None]

            def detect_start():
                if self.heavy_in_progress():
                    return 'flower'
                if not self.is_mouse_forte_full() and self.on_field():
                    now = time.time()
                    if gone_since[0] is None:
                        gone_since[0] = now
                    if now - gone_since[0] >= self.HEAVY_PROMPT_GONE_SETTLE:
                        return 'alt'
                else:
                    gone_since[0] = None
                return False

            res = self.task.wait_until(
                detect_start, time_out=self.HEAVY_START_TIMEOUT,
                pre_action=self.check_combat)
            if res is True:
                return 'flower', None
            if res in ('flower', 'alt'):
                return res, gone_since[0]
            return None, None

        try:
            self.task.mouse_down()
            held = True
            mode, consumed_at = wait_heavy_start()
            if not mode and self.task.wait_until(
                    self.heavy_still_ready, time_out=self.HEAVY_RETRY_CHECK):
                # Nothing was consumed, so the hold never reached the game.
                self.logger.info('Lily heavy channel did not start, pressing again')
                self.task.mouse_up()
                held = False
                self.sleep(self.HEAVY_RETRY_GAP)
                self.task.mouse_down()
                held = True
                mode, consumed_at = wait_heavy_start()
            if not mode:
                self.logger.warning('Lily heavy channel did not start')
                return False
            if mode == 'alt':
                alt_start = consumed_at if consumed_at is not None else time.time()
                res = self.task.wait_until(
                    lambda: 'flower' if self.heavy_in_progress()
                    else ('done' if time.time() - alt_start >= self.HEAVY_ALT_HOLD else False),
                    time_out=self.HEAVY_ALT_HOLD + 0.5, pre_action=self.check_combat)
                if res == 'flower':
                    mode = 'flower'
                else:
                    finished = bool(res)
            if mode == 'flower':
                finished = bool(self.task.wait_until(
                    lambda: not self.heavy_in_progress(), time_out=self.HEAVY_TIMEOUT,
                    settle_time=0.15, pre_action=self.check_combat))
        finally:
            if held:
                self.task.mouse_up()
        if finished:
            # The prompt disappears at the start of the uninterruptible finisher.
            self.sleep(0.7)
            if mode == 'alt':
                self.logger.info('Lily heavy finisher completed (alternate form)')
            else:
                self.logger.info('Lily heavy finisher completed')
        else:
            self.logger.warning('Lily heavy channel did not finish before timeout')
        return finished
