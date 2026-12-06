import time

import cv2  # [team] 云端读星数用
import numpy as np  # [team] 云端读星数用

from src.char.BaseChar import BaseChar


class Aemeath(BaseChar):
    LIBERATION_COOLDOWN = 25
    LIBERATION_FORCE_DURATION = 30
    LIB2_PREPARE_WINDOW = 8
    INTRO_LIBERATION_DELAY = 14
    # [team] 无变奏入场时允许"弹出"(直接切走等增益)的次数上限, 超过后只要大招亮着就直接开打; 云端识别更易漏, 只弹 1 次
    TEAM_MAX_BOUNCE = 2
    # [team] 云端自 2026.12.06-2 起不再弹出(见 do_perform 的云端分支), 下面这个值只剩 team_should_rotate 里的旧分支引用
    TEAM_MAX_BOUNCE_CLOUD = 1
    # [team] PC 端距上次完整输出超过该秒数且大招亮着也直接开打(云端用上面的 LIBERATION_FORCE_DURATION=30)
    TEAM_FORCE_DURATION = 45
    # [team] 距上次完整输出超过该秒数时无条件开打, 保证爱弥斯不会被协奏/增益漏检永久饿死
    TEAM_HARD_FORCE_DURATION = 60
    # [team] 单次站场硬上限(扣除大招动画), 防止重击不断重置 12s 窗口导致赖场
    TEAM_TURN_HARD_LIMIT = 24
    # [team] 弹出前清长动作条重击的总时限, 原 while 没有超时
    TEAM_BOUNCE_HEAVY_TIME_OUT = 4
    # [team] 变奏入场时大招 CD 超过该秒数才让位: perform_everything 本身能等 12s(一段放出后窗口还会重置),
    # 留 2s 给 OCR 误差; 10s 以内留场等一段, 不浪费琳奈的变奏/延奏, 也少一次依赖协奏读数的换人
    TEAM_CD_LEAVE_THRESHOLD = 10
    # [team] 以下常量只给云端(is_browser)状态机用, 数值取自 2026-12-06 云端实跑日志
    # [team] 一段解放(过载)开启的状态时长, 按扣除动画冻结的时间算: 实测 59.2s 时状态还在、60.0s 时已结束
    TEAM_STATE_DURATION = 60
    # [team] 大招图标需连续亮这么久(约两圈循环)才按 r: 实跑里误亮都只有 1~3 帧(<=0.13s), 真能放的会一直亮到放出
    TEAM_LIB_STABLE = 0.15
    # [team] 状态内且还没打出强化重击时, 按机制二段不可能可用, 图标要稳定亮这么久才试一次(只为状态记录出错时自愈)
    TEAM_LIB_STABLE_IN_STATE = 0.4
    # [team] 相邻两圈循环之间超过这么久没看过图标, 就不算"连续亮"(中间放过技能/动画)
    TEAM_LIB_SEEN_GAP = 0.35
    # [team] 按 r 没反应后的退避秒数: 实跑 30 次空按共耗 16s; 刚打出重击等二段时用短退避(重击松手后 0.4~2.3s 二段才按得出)
    TEAM_LIB_RETRY_BACKOFF = 1.5
    TEAM_LIB2_RETRY_BACKOFF = 0.3
    # [team] 强化重击打出后这么久内只等二段解放、不放强化E(强化E 扣 100 同步率, 二段要求同步率 200)
    TEAM_LIB2_AFTER_HEAVY_WINDOW = 5
    # [team] 按住至少这么久长动作条才消失, 才算打出了强化重击(实测 1.07~1.11s); 更短就消失的是长动作条单帧误检
    TEAM_HEAVY_MIN_HOLD = 0.5
    # [team] 解放动画时长分界: 实测一段 4.22~4.33s(10 次)、二段 5.08~5.18s(6 次)
    TEAM_LIB2_ANIM_MIN = 4.7
    # [team] 不在状态内时, 这么久没有强化E/解放可放就离场(实测强化E 提示在入场后 2.1s、上一次 E 结束后 2.9~3.4s 出现,
    # 最慢一次 4.1s); 原 4.0 只剩约 1s 余量, 漏一次提示就会在 E→E→一段→重击→二段 中途离场, 放宽到 5.5
    TEAM_IDLE_LEAVE = 5.5
    # [team] 状态内的空转上限: 这么久没放出强化E/解放/重击就先离场(状态跨轮保留, 下一轮带着新增益接着打)。
    # 实跑成功轮里两次 E 最长间隔 7.9s; 失败轮的第二个 E 提示一直没亮, 干站到 24s 硬上限只会让琳奈延奏/莫宁干涉标记过期
    TEAM_STATE_IDLE_LEAVE = 10
    # [team] 还没记录过二段时, 状态内读到的大招 CD 与"一段 CD 推算值"相差在这么多秒内就认定状态已提前结束
    # (实跑 T2: 推算 14.1s、实读 13.0s)
    TEAM_STAGE1_CD_MATCH = 3
    # [team] 云端强化E 模板分数达到这个值但不到 0.7 时写一条日志, 用来判断是否因阈值漏检(判定阈值仍是 0.7)
    TEAM_E_SCORE_LOG_MIN = 0.4
    # [team] 不在状态内、只是在等一段解放的短 CD(<= TEAM_CD_LEAVE_THRESHOLD)时, 最多空转这么久(沿用原 12s 窗口)
    TEAM_WAIT_LIB_MAX = 12
    # [team] 云端: 回路条上方四颗星在 1920x1080 画面上的取样点(左 2 右 2, 从左到右依次点亮), 按实际画面尺寸缩放。
    # 第三次实跑录像核对: 一段解放后 2 星、每次强化E +1、满 4 星后 0.4s 内出现重击提示、重击后星被收走
    TEAM_STAR_POINTS = ((850, 988), (883, 988), (1018, 988), (1050, 988))
    # [team] 取样窗半径(1920 宽时 9x9)。窗内最亮的 1/4 像素的灰度均值 >= TEAM_STAR_LIT 算亮、< TEAM_STAR_DARK 算暗,
    # 落在两者之间算读不出; 窗内超过 3/4 的像素灰度 > 200 是整片被特效泛白, 也算读不出。录像里亮星 242~255, 暗位 <= 182
    TEAM_STAR_HALF = 4
    TEAM_STAR_LIT = 225
    TEAM_STAR_DARK = 200
    # [team] 满 4 星后最多等这么久重击提示(录像里 0.4s 内出现), 期间只普攻、不放强化E、不按 r; 超时退回原逻辑
    TEAM_STAR4_WAIT = 2.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.enhance_e_cast_this_turn = False
        self.lib2_cast_this_turn = False
        self.must_cast_lib2_this_turn = False
        # [team] 本队新增状态: 连续弹出次数/上次弹出时间/上次进入完整输出时间/本轮解放次数/本轮起始时间
        self.team_bounce_count = 0
        self.team_last_bounce_time = -1
        self.team_last_rotation_time = -1
        self.team_lib_cast_count = 0
        self.team_turn_start = 0
        # [team] 云端状态机的跨轮状态: 上次一段解放放完的时间(-1=不在状态内)/上次二段放完的时间/
        # 本次状态内打出强化重击的时间(-1=还没打)
        self.team_stage1_time = -1
        self.team_stage2_time = -1
        self.team_heavy_time = -1
        # [team] 云端按 r 的门槛状态: 退避到期时间/图标开始连续亮的时间/上次看到亮的时间/
        # 已确认的大招 CD 到期时间/上一次 CD 读数推算的到期时间(待下一次读数确认)
        self.team_lib_retry_after = 0
        self.team_lib_lit_since = 0
        self.team_lib_lit_seen = 0
        self.team_lib_cd_until = 0
        self.team_lib_cd_read = 0
        # [team] 云端星数的辅助状态: 上一次读到的有效星数(-1=还没读到)/读数是否可信(无缘无故减少后置 False, 下次解放放出时恢复)/
        # 第一次读到满 4 星的时间(0=没在等重击提示)/上一次因星数不足跳过 r 时的星数(只为日志去重)
        self.team_star_last = -1
        self.team_star_trusted = True
        self.team_star4_since = 0
        self.team_star_skip_logged = -1
        # [team] 本轮时间线(每轮在 do_perform 里重置, 只给离场前那条日志用): 事件列表 / 本轮解放动画总时长 / 本轮入场时有没有变奏
        self.team_events = []
        self.team_turn_lib_anim = 0
        self.team_turn_intro = False

    def team_note(self, what):
        # [team] 记一条本轮事件(相对入场的墙钟秒), 不参与任何判断
        self.team_events.append(f'{what}@{time.time() - self.team_turn_start:.1f}')

    def team_log_turn(self, kind):
        # [team] 每轮离场前记一条 INFO, 下次实跑可以直接从日志核对站场时间(不含随后的切人耗时):
        # wall=墙钟站场; lib_anim=解放动画(塔计时器全程暂停); e_anim=强化E 动画(第四次实跑对照塔计时器: 2.2~2.9s 的动画里
        # 计时器只停 1.1~1.6s); field=wall-lib_anim, 即"扣掉解放过场后的站场", 比塔计时秒多出强化E 时停的那 2.5~3s。
        # 后面是各动作相对入场的墙钟时刻(lib1_end/lib2_end 是动画播完的时刻)
        wall = time.time() - self.team_turn_start
        frozen = wall - self.time_elapsed_accounting_for_freeze(self.team_turn_start)
        e_anim = max(0.0, frozen - self.team_turn_lib_anim)
        self.logger.info(f'Aemeath team turn ({kind}): wall {wall:.1f}s field {wall - self.team_turn_lib_anim:.1f}s '
                         f'(lib_anim {self.team_turn_lib_anim:.1f}s e_anim {e_anim:.1f}s), intro {int(self.team_turn_intro)} '
                         f'lib_casts {self.team_lib_cast_count} lib2 {int(self.lib2_cast_this_turn)} '
                         f'stars {self.team_star_last} | ' + ' '.join(self.team_events))

    def lib2_available(self):
        return bool(self.task.find_one('aemeath_lib2', threshold=0.7))

    def team_starved_seconds(self):
        # [team] 距上次进入完整输出(或本场战斗开始)的真实秒数, 作为兜底计时
        return time.time() - max(self.team_last_rotation_time, self.task.combat_start)

    def team_hard_starved(self):
        # [team] 饿到硬上限: 不再做任何增益/CD 判断, 直接开打
        return self.team_starved_seconds() >= self.TEAM_HARD_FORCE_DURATION

    def team_liberation_lit(self):
        # [team] 大招图标需连续亮 0.15s 才算可用, 不用单帧结果做"无变奏强开"这种不可逆决定
        if not self.task.use_liberation:
            return False
        return bool(self.task.wait_until(self.liberation_available, time_out=0.6, settle_time=0.15,
                                         post_action=self.click_with_interval))

    def team_should_rotate(self):
        # [team] 固定轴(莫宁→琳奈→爱弥斯)下的入场判定, 取代原 has_all_buff() and has_intro:
        # 1) 带变奏入场(只可能来自琳奈, 琳奈延奏在身)就开打, 莫宁的增益标记依赖协奏读数, 漏读时不再把爱弥斯弹走;
        # 2) 无变奏: 先弹出让辅助补协奏, 弹够次数或饿够时间且大招确实亮着就开打;
        # 3) 饿到硬上限无条件开打。每条都有上限, 不会出现"永远等不到增益"的死循环。
        if self.has_intro:
            return True
        if self.team_last_bounce_time < self.task.combat_start:
            self.team_bounce_count = 0
        starved = self.team_starved_seconds()
        if self.team_hard_starved():
            self.logger.info(f'Aemeath team fallback: starved {starved:.1f}s, force rotation')
            return True
        browser = self.task.is_browser()
        max_bounce = self.TEAM_MAX_BOUNCE_CLOUD if browser else self.TEAM_MAX_BOUNCE
        force_time = self.LIBERATION_FORCE_DURATION if browser else self.TEAM_FORCE_DURATION
        if self.team_bounce_count >= max_bounce or starved >= force_time:
            if self.team_liberation_lit():
                self.logger.info(f'Aemeath team fallback: no intro, bounced {self.team_bounce_count} '
                                 f'starved {starved:.1f}s, liberation lit, rotate anyway')
                return True
        return False

    def team_liberation_cd_too_long(self):
        # [team] 变奏入场后读一次大招 CD: 剩余超过 TEAM_CD_LEAVE_THRESHOLD(10s) 时, 原逻辑会平 A 干等 12s 后带着半套离场,
        # 不如立刻让位给辅助再转一轮。需两帧 OCR 读数一致才生效, 读不到 CD(返回 0)时按原逻辑留场。
        if not self.task.use_liberation:
            return False
        self.task.next_frame()
        if self.lib2_available() or self.liberation_available():
            return False
        cd = self.task.get_cd('liberation')
        if cd <= self.TEAM_CD_LEAVE_THRESHOLD:
            return False
        self.task.next_frame()
        cd_again = self.task.get_cd('liberation')
        too_long = cd_again > self.TEAM_CD_LEAVE_THRESHOLD and abs(cd_again - cd) < 1.5
        if too_long:
            self.logger.info(f'Aemeath team: liberation cd {cd_again:.1f}s too long, leave and come back later')
        return too_long

    def team_record_bounce(self):
        # [team] 记录一次弹出, 供 team_should_rotate 计数
        self.team_bounce_count += 1
        self.team_last_bounce_time = time.time()

    def waits_for_intro(self):
        # 有副C(爱达千、爱达穗、爱琳莫)时只在变奏入场输出，两个队友都不是副C时由爱弥斯站场输出
        teammates = [char for char in getattr(self.task, 'chars', []) if char and char is not self]
        return len(teammates) != 2 or any(char.is_sub_dps for char in teammates)

    def do_perform(self):
        self.enhance_e_cast_this_turn = False
        self.lib2_cast_this_turn = False
        # [team] 每轮重置本轮解放计数与站场计时
        self.team_lib_cast_count = 0
        self.team_turn_start = time.time()
        # [team] 每轮重新给"满 4 星等重击提示"计时(星数和可信标记跨轮保留)
        self.team_star4_since = 0
        # [team] 每轮重置时间线记录
        self.team_events = []
        self.team_turn_lib_anim = 0
        self.team_turn_intro = bool(self.has_intro)
        if self.task.is_browser():
            # [team] 云端不再"弹出": 实跑 5 次 1 秒弹出全部发生在状态内(那时二段图标本来就是暗的, 等 0.6s 图标亮必然超时),
            # 且云端协奏读数偏低、has_intro=False 不代表没吃到变奏。所以云端一上场就走状态机干活, 由状态机自己决定何时离场
            if self.has_intro:
                self.continues_normal_attack(2.1)
            self.team_last_rotation_time = time.time()
            self.team_bounce_count = 0
            self.team_lib_lit_since = 0
            self.team_cloud_rotation()
            # [team] 离场前记时间线
            self.team_log_turn('cloud')
            return self.switch_next_char()
        # [team] 以下为 PC 流程, 与上一版相同
        # [team] 入场判定改用 team_should_rotate(原为 has_all_buff() and has_intro, 云端增益标记漏读会让爱弥斯一直被弹走)
        self.must_cast_lib2_this_turn = self.team_should_rotate()
        intro_attack_done = False
        # [team] 因大招 CD 过长而让位不是"无变奏弹出", 单独标记, 不占用 team_should_rotate 的弹出次数
        cd_leave = False
        if self.must_cast_lib2_this_turn and self.has_intro:
            # [team] 变奏入场先打完原有的 2.1s 普攻(入场动画期间 HUD 不稳), 再读大招 CD 决定留场还是让位
            self.continues_normal_attack(2.1)
            intro_attack_done = True
            if not self.team_hard_starved() and self.team_liberation_cd_too_long():
                self.must_cast_lib2_this_turn = False
                cd_leave = True
                # [team] 让位前把变奏带来的强化E+声骸先放掉(原循环在大招不可用时第一件事也是放它), 只查一次、不等待
                if self.enhance_e_available():
                    if self.click_resonance(has_animation=True, send_click=True, animation_min_duration=0.5,
                                            time_out=1.5)[0]:
                        self.record_enhance_e()
                        self.click_echo(time_out=0)
        if not self.must_cast_lib2_this_turn and self.waits_for_intro():
            # [team] 原 while self.has_long_action() 没有超时, 加总时限
            bounce_start = time.time()
            while self.has_long_action() and time.time() - bounce_start < self.TEAM_BOUNCE_HEAVY_TIME_OUT:
                if self.handle_heavy():
                    self.sleep(0.3)
            if not cd_leave:
                self.team_record_bounce()
            # [team] 离场前记时间线
            self.team_log_turn('pc leave')
            return self.switch_next_char()
        elif self.has_intro and not intro_attack_done:
            self.continues_normal_attack(2.1)

        # [team] 进入完整输出: 重置饿死计时与弹出计数
        self.team_last_rotation_time = time.time()
        self.team_bounce_count = 0
        self.perform_everything()

        # [team] 离场前记时间线
        self.team_log_turn('pc rotation')
        self.switch_next_char()

    def team_star_count(self):
        # [team] 仅云端: 读回路条上方的星数(0~4); 读不出返回 -1, 调用方按"没有星数信息"走原逻辑。
        # 只在队伍 HUD 可见时读(动画里那几个点是场景画面); 四个点必须从左到右连续点亮,
        # 出现"中间亮两边暗"之类的排布(重击后星往中间收的过场)也算读不出
        if not self.task.is_browser() or not self.task.in_team()[0]:
            return -1
        try:
            frame = self.task.frame
            height, width = frame.shape[:2]
            scale_x, scale_y = width / 1920, height / 1080
            half = max(2, int(round(self.TEAM_STAR_HALF * scale_x)))
            lit = []
            for point_x, point_y in self.TEAM_STAR_POINTS:
                x, y = int(round(point_x * scale_x)), int(round(point_y * scale_y))
                patch = np.ascontiguousarray(frame[y - half:y + half + 1, x - half:x + half + 1, :3])
                gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).ravel()
                if gray.size < (2 * half + 1) ** 2 or np.count_nonzero(gray > 200) > gray.size * 0.75:
                    return -1
                top = float(np.sort(gray)[-max(1, gray.size // 4):].mean())
                if top >= self.TEAM_STAR_LIT:
                    lit.append(True)
                elif top < self.TEAM_STAR_DARK:
                    lit.append(False)
                else:
                    return -1
        except Exception as e:
            self.logger.debug(f'Aemeath team: star read failed {e!r}')
            return -1
        count = sum(lit)
        if lit != [True] * count + [False] * (len(lit) - count):
            return -1
        return count

    def team_star_guard(self, in_state):
        # [team] 读星数, 每次变化记一条 INFO 日志, 并返回"可以拿来做判断"的星数(否则 -1)。
        # 星数只是附加门槛: 读不出、读数不可信、不在状态内、本状态已打出过强化重击时都返回 -1, 此时完全按原逻辑走。
        # 可信性: 星只会被强化重击收走或在解放后重置; 没记录到重击/解放星数却减少了(读错了, 或重击打出了但没记上),
        # 就把读数标成不可信, 直到下一次解放放出
        stars = self.team_star_count()
        if stars < 0:
            return -1
        if stars != self.team_star_last:
            self.logger.info(f'Aemeath team: stars {self.team_star_last} -> {stars}')
            if stars < self.team_star_last and self.team_heavy_time <= 0 and self.team_star_trusted:
                self.team_star_trusted = False
                self.logger.info('Aemeath team: stars dropped without a recorded heavy/liberation, '
                                 'ignore stars until next liberation')
            self.team_star_last = stars
        if not self.team_star_trusted or not in_state or self.team_heavy_time > 0:
            return -1
        return stars

    def team_star4_waiting(self, stars):
        # [team] 满 4 星(状态内、还没重击): 重击提示马上就到, 这几圈只普攻等它, 不放强化E(白扣同步率)、不按 r(按不出);
        # 最多等 TEAM_STAR4_WAIT, 提示一直认不到就退回原逻辑
        if stars != 4:
            if stars >= 0:
                self.team_star4_since = 0
            return False
        now = time.time()
        if self.team_star4_since == 0:
            self.team_star4_since = now
        return now - self.team_star4_since < self.TEAM_STAR4_WAIT

    def team_in_state(self):
        # [team] 一段解放开启的状态是否还在(跨轮保留, 二段放出后清掉); 只是按时间推算, 推错时靠 team_lib_gate 自愈
        if self.team_stage1_time <= 0:
            return False
        if self.time_elapsed_accounting_for_freeze(self.team_stage1_time) < self.TEAM_STATE_DURATION:
            return True
        # [team] 状态到期: 连同状态内的重击记录一起清掉, 旧的重击记录不能留到下一个状态
        self.team_stage1_time = -1
        self.team_heavy_time = -1
        return False

    def team_heavy_pending(self):
        # [team] 强化重击刚打出、二段还没放: 这段时间唯一要做的事是按出二段解放;
        # 若此时确认二段还在 CD(紧跟上一轮二段开的状态), 就等到 CD 走完, 整体仍受单轮硬上限约束
        # [team] 只在状态内才算(不在状态内没有二段可等, 照常放强化E/按空转离场)
        if self.team_heavy_time <= 0 or not self.team_in_state():
            return False
        now = time.time()
        if now - self.team_heavy_time < self.TEAM_LIB2_AFTER_HEAVY_WINDOW:
            return True
        # [team] "等 CD 走完"只对本轮打出的重击生效: 重击记录只在解放放出时才清, 上一轮留下的旧记录
        # 遇到 R 上任何一个已确认的 CD 都会让她整段 CD 不放强化E、只普攻
        return self.team_heavy_time >= self.team_turn_start and now < self.team_lib_cd_until

    def team_lib_gate(self, stable_time):
        # [team] 云端按 r 前的门槛, 取代单帧的 liberation_available():
        # 1) 图标框里要有白色像素且本帧 OCR 没读到 CD(与 liberation_available 相同);
        # 2) 记住上次读到的 CD: 连续两次读数吻合就采信, 在它走完之前本帧读成 0 视为漏读
        #    (实跑 T7: CD 从 11.1 倒数到 0.5 的过程中因为漏读空按了 8 次 r);
        # 3) 图标要连续亮满 stable_time 才返回 True。
        now = time.time()
        if not self.task.use_liberation or not self.task.box_highlighted('liberation'):
            self.team_lib_lit_since = 0
            return False
        cd = self.task.get_cd('liberation')
        if cd > 0.2:
            expire = now + cd
            if abs(expire - self.team_lib_cd_read) < 1.5:
                self.team_lib_cd_until = expire
                # [team] 记录说还在状态内, 图标上却出现 CD 数字, 而上次二段的 CD 早该走完: 这只能是一段的 CD,
                # 说明状态已提前结束(实跑 T2: 一段放出 13s 后状态就没了), 清掉记录, 按"不在状态内"处理。
                # [team] 没记录过二段(刚启动)时改为和一段 CD 的推算值比: 25s 减去一段放出后扣冻结的时间, 对得上就是一段的 CD
                if self.team_stage1_time > 0:
                    if self.team_stage2_time > 0:
                        ended_early = self.time_elapsed_accounting_for_freeze(
                            self.team_stage2_time) > self.LIBERATION_COOLDOWN + 6
                    else:
                        stage1_cd = self.LIBERATION_COOLDOWN - self.time_elapsed_accounting_for_freeze(
                            self.team_stage1_time)
                        ended_early = abs(cd - stage1_cd) < self.TEAM_STAGE1_CD_MATCH
                    if ended_early:
                        self.logger.info(f'Aemeath team: liberation cd {cd:.1f}s seen in state, state ended early')
                        self.team_stage1_time = -1
                        # [team] 状态没了, 状态内的重击记录一并作废
                        self.team_heavy_time = -1
            self.team_lib_cd_read = expire
            self.team_lib_lit_since = 0
            return False
        if now < self.team_lib_cd_until - 0.5:
            self.team_lib_lit_since = 0
            return False
        if self.team_lib_lit_since == 0 or now - self.team_lib_lit_seen > self.TEAM_LIB_SEEN_GAP:
            self.team_lib_lit_since = now
        self.team_lib_lit_seen = now
        return now - self.team_lib_lit_since >= stable_time

    def team_last_anim_duration(self, since):
        # [team] click_liberation 结束时会把动画时长记进 task.freeze_durations, 取本次按键之后记的最后一条
        durations = self.task.freeze_durations
        if durations and durations[-1][0] >= since:
            return durations[-1][1]
        return 0

    def team_cloud_lib(self, heavy_pending, in_state, stars=-1):
        # [team] 云端的解放: 只在"可能放得出"时才按 r。
        # 刚打出强化重击: 图标一亮就按(二段只有这时才放得出), 按不出只短退避;
        # 不在状态内: 图标稳定亮 TEAM_LIB_STABLE 才按(一段);
        # 状态内还没重击: 按机制二段不可能可用, 基本不按, 图标稳定亮很久才试一次。
        # 等解放生效期间继续点左键(send_click=True), 不再出现 0.5s 完全不出手的空档。
        now = time.time()
        if now < self.team_lib_retry_after:
            return False
        if heavy_pending:
            stable_time = 0
        elif in_state:
            stable_time = self.TEAM_LIB_STABLE_IN_STATE
        else:
            stable_time = self.TEAM_LIB_STABLE
        if not self.team_lib_gate(stable_time):
            return False
        is_lib2 = self.lib2_available()
        # [team] 星数门槛(附加): stars 只有在"状态内、读数可信、本状态还没打出强化重击"时才 >= 0。此时星不足 4 且 R 是二段图标
        # (aemeath_lib2 只说明形态, 灰着也有 0.9 以上), 二段不可能放出, 不按 r, 省掉一次 0.5s 的空等;
        # R 不是二段图标时不拦(可能是状态记录错了、其实该放一段), 仍按原来的"稳定亮 0.4s 试一次"自愈
        # [team] 读到 0 星也不拦(只拦 1~3 星): 状态内还没重击时至少有 2 星(一段解放给 2 星), 读到 0 要么是读错, 要么是重击其实已经打出
        # 但没记上(按住不足 TEAM_HEAVY_MIN_HOLD), 而之前一直没读到过星时"无故减少"那条规则发现不了; 这时拦 r 会把二段一直挡到状态结束
        if is_lib2 and 1 <= stars < 4:
            if self.team_star_skip_logged != stars:
                self.team_star_skip_logged = stars
                self.logger.info(f'Aemeath team: {stars} stars and no heavy yet, skip stage2 liberation press')
            self.team_lib_lit_since = 0
            return False
        cast_start = time.time()
        liberated = self.click_liberation(wait_if_cd_ready=0, send_click=True)
        self.team_lib_lit_since = 0
        if not liberated:
            backoff = self.TEAM_LIB2_RETRY_BACKOFF if heavy_pending else self.TEAM_LIB_RETRY_BACKOFF
            self.team_lib_retry_after = time.time() + backoff
            return False
        self.team_lib_cast_count += 1
        anim = self.team_last_anim_duration(cast_start)
        # [team] 时间线: 累计本轮解放动画时长
        self.team_turn_lib_anim += anim
        # [team] 图标含义在一段/二段之间切换, 旧的 CD 记忆作废
        self.team_lib_cd_until = 0
        self.team_lib_cd_read = 0
        self.team_heavy_time = -1
        # [team] 解放放出后星数重新计: 清掉上次读数和日志去重标记, 恢复可信
        self.team_star_last = -1
        self.team_star_trusted = True
        self.team_star4_since = 0
        self.team_star_skip_logged = -1
        # [team] 判定放出的是哪一段: 量到动画时长就只按时长分(一段 4.22~4.33s、二段 5.08~5.18s, 16 次无重叠);
        # 按键前单帧的二段图标模板可能误判, 把一段记成二段会让她刚开一段就离场、状态记录也被清掉,
        # 所以模板和"同一轮第二次解放"只在量不到时长时兜底
        if anim > 0:
            is_stage2 = anim >= self.TEAM_LIB2_ANIM_MIN
        else:
            is_stage2 = is_lib2 or self.team_lib_cast_count >= 2
        if is_stage2:
            self.lib2_cast_this_turn = True
            self.team_stage1_time = -1
            self.team_stage2_time = time.time()
            self.logger.info(f'Aemeath team: stage2 liberation cast, anim {anim:.2f}s')
            # [team] 时间线: 二段动画播完的时刻
            self.team_note('lib2_end')
        else:
            self.team_stage1_time = time.time()
            self.logger.info(f'Aemeath team: stage1 liberation cast, anim {anim:.2f}s, state opened')
            # [team] 时间线: 一段动画播完的时刻
            self.team_note('lib1_end')
        return True

    def team_nothing_left(self, idle_start):
        # [team] 不在状态内时的离场判定: TEAM_IDLE_LEAVE 秒内没放出强化E/解放就离场, 不再干站;
        # 例外(最多到 TEAM_WAIT_LIB_MAX): 一段图标正亮着在等稳定, 或确认一段 CD 在 TEAM_CD_LEAVE_THRESHOLD 以内
        idle = self.time_elapsed_accounting_for_freeze(idle_start)
        if idle < self.TEAM_IDLE_LEAVE:
            return False
        now = time.time()
        if idle < self.TEAM_WAIT_LIB_MAX:
            if self.team_lib_lit_since > 0 and now - self.team_lib_lit_seen <= self.TEAM_LIB_SEEN_GAP:
                return False
            if 0 < self.team_lib_cd_until - now <= self.TEAM_CD_LEAVE_THRESHOLD:
                return False
        self.logger.info(f'Aemeath team: not in state, nothing to cast for {idle:.1f}s, leave')
        return True

    def team_state_stalled(self, idle_start):
        # [team] 状态内的离场判定: TEAM_STATE_IDLE_LEAVE 秒内没放出强化E/解放/重击、眼下也没有重击提示, 就先离场,
        # 状态跨轮保留。实跑失败的 5 轮都是一段后只出一次 E 就再没有提示, 多站到 24s 也等不来
        idle = self.time_elapsed_accounting_for_freeze(idle_start)
        if idle < self.TEAM_STATE_IDLE_LEAVE or self.has_long_action():
            return False
        self.logger.info(f'Aemeath team: in state, nothing to cast for {idle:.1f}s, leave and continue next turn')
        return True

    def team_cloud_rotation(self):
        # [team] 云端状态机, 取代"弹出 + 12s 窗口": 每圈按 重击 > 强化E > 解放 > 普攻 的顺序做当前能做的事。
        # 先后顺序的依据: 强化E 的提示只在普攻第 4 段后保留 5s, 一段动画就要 4.25s, 所以提示亮着就先放 E 再开一段;
        # 提示没亮就不等, 直接开一段(一段 +30 同步率、+1 星, 只会让第一个 E 来得更早)。
        # 二段解放只在强化重击之后才按(实跑 5 次成功全是 重击→二段, 重击前按 r 全部无效)。
        # 离场: 二段放出 / 单轮硬上限 / 不在状态内且没事可做 / 状态内连续 TEAM_STATE_IDLE_LEAVE 秒没有进展。
        # 状态内不再按"一段后 12s"离场(实跑 5 次失败都是这样走的), 每放出一次强化E/解放/重击就重新计时;
        # 没打完就离场时状态跨轮保留, 下一轮接着打。
        idle_start = self.team_turn_start
        while self.time_elapsed_accounting_for_freeze(self.team_turn_start) <= self.TEAM_TURN_HARD_LIMIT:
            heavy_pending = self.team_heavy_pending()
            in_state = self.team_in_state()
            # [team] 重击后等二段时不按空转离场; 其余按是否在状态内分别判定
            if not heavy_pending:
                if in_state:
                    if self.team_state_stalled(idle_start):
                        return
                elif self.team_nothing_left(idle_start):
                    return
            self.cycle_start()
            # [team] 星数(附加门槛, 读不出/不可信时是 -1, 下面两处判断都不生效, 等同原逻辑)
            stars = self.team_star_guard(in_state)
            star4_waiting = self.team_star4_waiting(stars)
            heavy_before = self.team_heavy_time
            if self.handle_heavy():
                # [team] 真打出了重击(记录时间变了)才重置空转计时, 不论是否在状态内
                if self.team_heavy_time != heavy_before:
                    idle_start = time.time()
                if not self.f_break():
                    self.sleep(0.1)
                self.check_combat()
                continue
            if star4_waiting:
                # [team] 满 4 星优先等重击: 这一圈只普攻, 下一圈开头的 handle_heavy 接重击提示
                self.click()
            elif not heavy_pending and self.enhance_e_available():
                clicked, _, animated = self.click_resonance(has_animation=True, send_click=True,
                                                            animation_min_duration=0.5, time_out=1.5)
                if clicked:
                    self.record_enhance_e()
                    self.click_echo(time_out=0)
                    self.task.next_frame()
                if animated:
                    idle_start = time.time()
                    # [team] 时间线: 强化E 动画播完的时刻
                    self.team_note('e_end')
            elif self.team_cloud_lib(heavy_pending, in_state, stars):
                if self.lib2_cast_this_turn:
                    return
                idle_start = time.time()
            else:
                self.click()
            self.cycle_sleep()
        self.logger.info('Aemeath team: turn hard limit reached, leave')

    def lib(self):
        is_lib2 = self.lib2_available()
        # [team] 时间线用: 记下按键前的时刻, 放出后取这次的动画时长
        cast_start = time.time()
        liberated = self.click_liberation(wait_if_cd_ready=0)
        if liberated:
            # [team] 时间线: 累计本轮解放动画时长, 记动画播完的时刻
            self.team_turn_lib_anim += self.team_last_anim_duration(cast_start)
            self.team_note('lib_end')
            # [team] 同一轮里第二次放出的解放必然是二段(一段 CD 25s > 单轮站场上限), 弥补 aemeath_lib2 模板单帧漏检;
            # 不降低模板阈值, 因为误判成二段会让她刚开一段就离场, 代价远大于漏检
            self.team_lib_cast_count += 1
            if is_lib2 or self.team_lib_cast_count >= 2:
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
        while self.time_elapsed_accounting_for_freeze(start) < 12:
            # [team] 单次站场硬上限: 重击会不断把 start 重置, 这里按本轮入场时间兜底
            if self.team_turn_start > 0 and self.time_elapsed_accounting_for_freeze(
                    self.team_turn_start) > self.TEAM_TURN_HARD_LIMIT:
                self.logger.info('Aemeath team: turn hard limit reached, leave')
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
                # [team] 一段解放放出后重新给足 12s 去完成 强化E→普攻→E→重击→二段, 避免等 CD 耗掉窗口后带着半套离场
                start = time.time()
                action_performed = True
            elif self.enhance_e_available():
                if self.click_resonance(has_animation=True, send_click=True, animation_min_duration=0.5,
                                        time_out=1.5)[0]:
                    self.record_enhance_e()
                    self.click_echo(time_out=0)
                    self.task.next_frame()
                # [team] 同上: 这里放出的若是一段解放也重置窗口
                if self.lib() and not self.lib2_cast_this_turn:
                    start = time.time()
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
        if self.task.is_browser():
            # [team] 云端: 先用低阈值取两张模板的实际分数, 判定仍是 >= 0.7(行为不变); 分数落在 0.4~0.7 之间时记日志,
            # 下次实跑可以直接看出强化E 提示有没有因为阈值被漏掉
            best = None
            for name in ('aemeath_e1', 'aemeath_e2'):
                box = self.task.find_one(name, threshold=self.TEAM_E_SCORE_LOG_MIN)
                if box and (best is None or box.confidence > best.confidence):
                    best = box
            if best is None:
                return None
            if best.confidence >= 0.7:
                return best
            self.logger.info(f'Aemeath team: enhance e near miss {best.name} {best.confidence:.2f} < 0.7')
            return None
        return self.task.find_one('aemeath_e1', threshold=0.7) or self.task.find_one('aemeath_e2',
                                                                                     threshold=0.7)

    def heavy_wait_highlight_down(self):
        self.task.mouse_down()
        # [team] 云端: 长动作条"消失"需稳定 0.1s 才松手, 防压缩视频单帧漏检导致重击提前松开; PC 保持原样(-1=默认)
        settle_time = 0.1 if self.task.is_browser() else -1
        ret = self.task.wait_until(lambda: not self.has_long_action(), time_out=1.2, settle_time=settle_time)
        self.task.mouse_up()
        self.sleep(0.01)
        return ret

    def handle_heavy(self):
        if not self.has_long_action():
            return False
        hold_start = time.time()
        if self.heavy_wait_highlight_down():
            # [team] 记录强化重击(返回值不变): 按住够久长动作条才消失, 才算真的打出, 之后才去按二段解放
            hold = time.time() - hold_start
            if hold >= self.TEAM_HEAVY_MIN_HOLD:
                self.team_heavy_time = time.time()
                self.logger.info(f'Aemeath team: enhanced heavy done, hold {hold:.2f}s')
                # [team] 时间线: 强化重击松手的时刻
                self.team_note('heavy_end')
            return True
        return False

    def on_combat_end(self, chars):
        self.switch_other_char()
