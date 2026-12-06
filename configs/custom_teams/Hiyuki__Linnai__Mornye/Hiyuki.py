import time
from src.char.BaseChar import BaseChar, SwitchPriority

class Hiyuki(BaseChar):
    # 在场/阶段总超时 (秒)
    FIELD_TIME_OUT: float = 16.0
    # Linnai BUFF 时长 (秒)
    LINNAI_FIELD_TIME_OUT: float = 18.0
    # hold_liberation 长按的总超时 (秒)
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
    # run3(2026-12-06 绯穗千队的云端实测) 4 轮里 3 轮没打出: 提示出现后 0.19-0.37s 就开始长按 R(T1/T4, 重击只按了 0.03/0.07s), 或把重击按在 F 击破的过场里
    # (T2, 0.69s)。只有 T3 按住 0.95s 打出了(伤害 69822, R 外圈由蓝变紫), 那一轮 lib2 末段 202708, 没打出的两轮是 112615 和 88496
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
    # 外圈只亮一段), 紫圈 27 帧蓝色最多 0.009、紫色占 0.096-0.305(蓝圈时背景闪光也能让紫色到 0.30, 所以判紫圈必须同时要求蓝色消失)
    LIB_RING_BLUE_MIN: float = 0.03
    LIB_RING_BLUE_GONE: float = 0.02
    LIB_RING_PURPLE_MIN: float = 0.08
    # [team] R 图标外圈两种颜色的范围(lib_ring_color 用)。取自 run3 云端录像外圈像素的 5%-95% 分位: 蓝圈 B 156-255 / G 114-236 / R 62-160,
    # 紫圈 B 154-253 / G 73-152 / R 75-199; 两个范围在 G、R 上错开, 互不重叠
    LIB_RING_BLUE_COLOR = {'r': (55, 135), 'g': (150, 240), 'b': (190, 255)}
    LIB_RING_PURPLE_COLOR = {'r': (100, 205), 'g': (65, 135), 'b': (150, 255)}
    # lib2 CD 等待时间 (秒)
    HOLD_LIB_CD_WAIT: float = 1.5
    # 重击/大招前等"重新锁定敌人(has_long_action2)"的最长等待 (秒): 超时仍未锁上则跳过本次, 不空招
    WAIT_LOCK_TIME_OUT: float = 2.0
    # [team] 云端: 入场后两种动作条都没读到时, 边普攻边复核的最长时间 (秒)
    CLOUD_ENTRY_STATE_WAIT: float = 0.8
    # [team] 云端: perform_standard 之后等 lib2 动作条(has_long_action2)出现的最长时间 (秒), 要盖住 lib1 动画
    CLOUD_ENTER_LIB2_WAIT: float = 2.5
    # [team] 云端: 循环中动作条单帧读不到时, 边普攻边复核的最长时间 (秒)
    CLOUD_STATE_CONFIRM: float = 0.6
    # [team] 云端: 长按重击期间回路图标单帧读不到时的复核时间 (秒), 复核期间不点击
    CLOUD_FORTE_CONFIRM: float = 0.15
    # [team] 云端: lib2 阶段超时出循环后, 仍在 lib2 状态时等大招图标亮起的最长时间 (秒)
    CLOUD_LIB2_FINAL_WAIT: float = 2.0
    # [team] 云端长按 lib2 松键后等队伍界面回来的最长时间(秒), 仅 is_browser() 生效, PC 仍是内置 3s。run3(绯穗千队)里过场从松键算起
    # 5.6-5.7s(4/4), 内置只等 3s 就去切人, 切人键有约 2s 全按进过场里(36 条 not in team while switching);
    # 切人循环里看不到队伍界面超过 5s(野外刷声骸是 3s)会被判成脱战, 所以不只是日志难看
    CLOUD_LIB2_TEAM_WAIT: float = 7.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lib_permission = True
        # [team] 内置的 lib2_count(回路重击计数)已删除, 换成下面这组"本轮大招态"的记录, 由 reset_blade_turn() 统一清零
        self.reset_blade_turn()
        # [team] 最近一次长按 lib2 松开 R 的时刻, 供 post_lib_settle 在云端计算还要不要再等
        self.lib2_release_time = 0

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

    def switch_out(self, con_full=False):
        """角色切出时重置状态"""
        super().switch_out(con_full)
        # [team] 原来这里清 lib2_count, 现在清本轮大招态的记录
        self.reset_blade_turn()

    def do_perform(self):
        if self.has_intro:
            self.continues_normal_attack(self.INTRO_NORMAL_ATTACK_TIME)

        # [team] 先把入场时的状态读成两个变量 (PC 上读取结果与内置的两次单帧判断相同), 供下面云端复核时改写
        in_base = bool(self.has_long_action())
        in_lib2 = (not in_base) and bool(self.has_long_action2())
        # [team] 云端: 入场首帧动作条可能被特效/压缩挡住, 两种状态都没读到就先边普攻边复核, 免得吃了琳奈延奏却立刻切走
        if self.task.is_browser() and not in_base and not in_lib2:
            def probe():
                nonlocal in_base, in_lib2
                in_base = bool(self.has_long_action())
                in_lib2 = (not in_base) and bool(self.has_long_action2())
                return in_base or in_lib2
            self.task.wait_until(probe, post_action=self.click, time_out=self.CLOUD_ENTRY_STATE_WAIT)

        # [team] perform_standard 的返回值: 放出了 lib1 或基础动作条已消失 (状态变了) 才为 True, 只有这时才在云端多等 lib2 动作条;
        # [team] 超时出来 (基础动作条还在, lib2 动作条不可能出现) 为 False, 不再白等
        lib2_expected = False
        if in_base and self.task.get_cd('liberation') <= self.STANDARD_LIB_CD_MAX:
            lib2_expected = self.perform_standard()

        # [team] 云端: lib1 动画因串流延迟被晚识别时这一帧还读不到 has_long_action2, 单帧判断会直接切人丢掉整段 lib2; PC 仍是内置的单帧判断
        if in_lib2 or self.cloud_confirm(self.has_long_action2, self.CLOUD_ENTER_LIB2_WAIT if lib2_expected else 0):
            lib_success = self.perform_lib()
            if lib_success:
                # [team] settle 改走 post_lib_settle(): PC 与内置相同; 云端已等到队伍界面回来, 不再额外空等
                self.post_lib_settle()
                self.switch_next_char()
                return

            elif self.lib_permission and self.liberation_available():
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

        # [team] 云端: has_long_action 单帧漏检不再直接结束本阶段, 先复核 CLOUD_STATE_CONFIRM 秒 (PC 仍为单帧)
        while self.cloud_confirm(self.has_long_action, self.CLOUD_STATE_CONFIRM) and self.time_elapsed_accounting_for_freeze(self.last_perform) < timeout:
            self.click_echo(time_out=0)
            self.click_resonance(send_click=False, time_out=0)

            if self.liberation_available():
                if self.click_liberation():
                    self.logger.debug('hiyuki perform lib1')
                    # [team] 返回 True 表示 lib1 已放出, 供 do_perform 决定要不要等 lib2 动作条
                    return True

            if self.is_mouse_forte_full():
                self.task.click(key="right")
                # [team] 云端: 回路图标单帧漏检会提前松开重击, 松手前先复核 (复核期间不点击, 不打断长按)
                self.heavy_click_forte(check_fun=lambda: self.cloud_confirm(self.is_mouse_forte_full, self.CLOUD_FORTE_CONFIRM, click=False))
                # [team] 云端: 大招 CD 的 OCR 读错时这里会再白等满 16 秒, 改为最多等到本阶段超时; PC 仍等 FIELD_TIME_OUT
                lib_wait = self.FIELD_TIME_OUT
                if self.task.is_browser():
                    lib_wait = max(0.5, timeout - self.time_elapsed_accounting_for_freeze(self.last_perform))
                # [team] 等不到大招时记一条 info 日志, 方便从云端实际日志里看这个上限是否真的触发 (能量确实不够还是识别问题)
                if not self.task.wait_until(self.liberation_available, post_action=self.click_with_interval, time_out=lib_wait):
                    self.logger.info(f'hiyuki lib1 not available {lib_wait:.1f}s after heavy')
                if self.click_liberation():
                    self.logger.debug('hiyuki perform lib1')
                    # [team] 同上, lib1 已放出
                    return True
            else:
                self.click(interval=0.1)
            self.sleep(0.05)
        # [team] 没放出 lib1 就出了循环: 没到超时说明是基础动作条消失 (状态变了, 也可能 lib1 其实放出去了只是没识别到) 返回 True;
        # [team] 到了超时说明基础动作条还在, 返回 False
        return self.time_elapsed_accounting_for_freeze(self.last_perform) < timeout

    def perform_lib(self):
        start = time.time()
        timeout = self.FIELD_TIME_OUT
        if self.has_intro and self.check_outro() == 'char_linnai':
            timeout = self.LINNAI_FIELD_TIME_OUT

        # [team] 开始记录本轮大招态(提示何时出现、重击按了多久、怎么确认的、lib2 何时开始长按), 供汇总日志使用
        self.reset_blade_turn(start)

        is_timeout = False

        # [team] 云端: has_long_action2 单帧漏检(丢帧/特效/击破动画)不再直接跳出去放兜底大招或切人, 先复核 CLOUD_STATE_CONFIRM 秒 (PC 仍为单帧)
        while self.cloud_confirm(self.has_long_action2, self.CLOUD_STATE_CONFIRM) and self.time_elapsed_accounting_for_freeze(start) < timeout:
            # 优化图像识别日志和复用
            # [team] 枯霜提示的识别挪到 F 击破和声骸之前: 提示在、重击这一步还没结束时(heavy_pending), 这一轮循环不按 F、声骸和 E,
            # 直接去按重击。run3(绯穗千队) T2 就是先按了 F, 重击的 0.69s 长按落在击破过场里没打出; T1/T4 是提示出现的同一轮先放了声骸
            lib_heavy_avail = self.lib_heavy_available()
            # [team] 云端: 这一帧提示分数在 0.55-0.7 之间时, 既不能当"没有提示"去按 F/声骸/E 或走预算兜底(run3 T2 就是提示在的时候按了 F),
            # 也不够算"出现": 先不按键复核最多 CLOUD_FORTE_UNSURE_WAIT 秒, 拿到确定的读数再往下走。PC 不进这个分支
            if not lib_heavy_avail and not self.heavy_done and self.forte_prompt_unsure():
                lib_heavy_avail = self.confirm_forte_prompt()
            self.logger.debug(f"hiyuki find mouse_forte: {lib_heavy_avail}")
            # [team] 记下提示第一次出现的时刻, 并判断要不要走兜底(不再等枯霜重击)
            self.track_forte_prompt(lib_heavy_avail, start)
            heavy_pending = lib_heavy_avail and not self.heavy_done
            if not heavy_pending:
                self.f_break()
                self.click_echo(time_out=0)

            is_timeout = self.time_elapsed_accounting_for_freeze(start) >= timeout - 0.5
            # [team] 本阶段预算快用完而提示一直没来: 不再等枯霜重击。走了这条兜底, 下面马上就长按 R(0 层归刃, 收不回来), 所以云端要求提示
            # 确实不在(forte_prompt_gone: 分数低于 0.55 且队伍界面在), 不能只凭这一帧没到 0.7; PC 条件不变
            if is_timeout and not heavy_pending and not self.heavy_done and (not self.task.is_browser() or self.forte_prompt_gone()):
                self.forte_heavy_fallback('budget')
            # [team] 内置条件是"重击计数够了或快超时"。现在是"枯霜重击这一步已经结束": 确认打出, 或走了兜底。重击没确认之前 R 亮着也不按
            if self.lib_permission and self.liberation_available() and self.heavy_done:
                if self.hold_liberation():
                    return True

            # 注意确认 click_resonance 的返回值类型，防止 TypeError
            # [team] 这一轮要按枯霜重击时跳过 E
            res_resonance = None if heavy_pending else self.click_resonance(send_click=False, time_out=0)
            if res_resonance and res_resonance[0]:
                if is_timeout:
                    break
                self.continues_normal_attack(self.POST_RES_NORMAL_ATTACK_TIME)
            # [team] 原来的条件是 self.lib_heavy_available(), 进来后长按到提示读不到就松手(上一版在云端松手前多复核 0.15s), 然后 0.5s 内 R 亮就
            # 长按 lib2。现在: 只在重击这一步还没结束时进来; 快超时也照样打(原来直接 break, 等于放弃这次重击); 按住并等确认
            # 交给 forte_heavy(); 只有确认打出后才在这里长按 lib2, 没确认就回到循环(提示还在会再按一次, 否则由兜底放行)。
            # 这支队没有穗穗延奏直接交给绯雪的情况, 不设墙钟期限, 只受本阶段 timeout 约束。提示在本阶段快结束时才出现的最坏情况会超出 timeout:
            # 云端复核提示 0.5s + 等锁定 WAIT_LOCK_TIME_OUT 2s + 重击等确认 3.6s, 即 lib2 最晚在 timeout 后约 6s 开始长按; 确认打出但 R 还没亮
            # 再加 CONFIRMED_LIB2_WAIT 最多 3s(合计约 9s)。吃琳奈延奏入场时常态阶段和本阶段各有 18s 上限(与内置相同), 琳奈延奏的持续时间
            # 没有核实过, lib2 是否落在里面要看实测; 没有依据定一条"来不及就放弃重击"的线, 而放弃重击每轮少 1 层归刃
            elif heavy_pending:
                if self.wait_locked(self.WAIT_LOCK_TIME_OUT) and self.forte_heavy():
                    # [team] 确认打出时 R 已经亮了就立刻长按; R 还没亮(能量不够)就回到循环继续普攻/居合, 等 R 亮了由上面的分支长按
                    if self.lib_permission and self.liberation_available() and self.hold_liberation():
                        return True
            elif bool(self.task.find_one('hiyuki_left', threshold=0.5)):
                self.task.wait_until(lambda: not bool(self.task.find_one('hiyuki_left', threshold=0.5)),
                                     post_action=self.click, time_out=3.0)
                if is_timeout:
                    break
                self.sleep(0.1)
            elif bool(self.task.find_one('hiyuki_right', threshold=0.5)):
                self.task.click(key="right", interval=1.0)
                self.sleep(0.1)
            else:
                self.click()

            self.sleep(0.05)
        
        # 循环外的兜底判定
        # [team] 枯霜重击已确认打出但 R 还没亮就出了循环: 再等一小会 R, 没确认打出时不等
        self.wait_lib2_energy()
        # [team] 云端: 超时出循环时大招可能只差一点 CD 或这一帧没读到图标亮, 只要还在 lib2 状态就边普攻边等一小会, 不白丢终结技
        # [team] 重击已确认打出的情况上面 wait_lib2_energy 已经等过, 这里不再叠加
        if self.task.is_browser() and self.heavy_confirm_at < 0 and self.lib_permission and not self.liberation_available() and self.has_long_action2():
            self.task.wait_until(self.liberation_available, post_action=self.click, time_out=self.CLOUD_LIB2_FINAL_WAIT)
        if self.lib_permission and self.liberation_available():
            if self.hold_liberation():
                self.logger.warning('hiyuki perform lib2 (final fallback)')
                # [team] 这里原有的 lib2_count 清零随计数一起删除
                return True

        return False

    def lib_heavy_available(self):
        return bool(self.task.find_one('hiyuki_lib_forte', threshold=0.7))

    def track_forte_prompt(self, prompt, start):
        """[team] 大招态每轮循环调用一次: 记下枯霜提示第一次出现的时刻, 并判断枯霜重击这一步要不要就此结束。

        prompt 是这一帧有没有看到提示, start 是进入大招态的时刻。下面几种情况会把 heavy_done 置真, 之后 R 一亮就长按 lib2:
        - 做过重击但当时没等到确认, 之后连续 2 轮循环提示都不在: 补认为已打出(prompt_gone_late);
        - 重击已经按满 FORTE_HEAVY_MAX_TRIES 次, 提示还在: 兜底 tries;
        - 提示出现后超过 FORTE_HEAVY_GIVE_UP 秒还没确认(比如一直锁不上敌人): 兜底 give_up;
        - 进入大招态后超过 NO_PROMPT_LIB2_TIME 秒(已扣冻结)提示一直没出现: 兜底 no_prompt。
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
            if self.time_elapsed_accounting_for_freeze(start) >= self.NO_PROMPT_LIB2_TIME:
                self.forte_heavy_fallback('no_prompt')
        elif now - self.prompt_at >= self.FORTE_HEAVY_GIVE_UP:
            self.forte_heavy_fallback('give_up')

    def forte_heavy_fallback(self, reason):
        """[team] 不再等枯霜重击(兜底): 记下原因并写 INFO 日志, 之后 R 能用就长按 lib2。"""
        self.heavy_done = True
        self.heavy_result = f'fallback:{reason}'
        prompt = f'+{self.prompt_at - self.blade_start:.1f}s' if self.prompt_at >= 0 else 'never'
        self.logger.info(f'hiyuki forte heavy fallback {reason} at +{time.time() - self.blade_start:.1f}s: prompt seen at {prompt}, '
                         f'heavy held {self.heavy_held:.2f}s (tries {self.heavy_tries}), hold liberation when available')

    def forte_heavy(self):
        """[team] 按住重击打出枯霜重击, 并等到能确认它已经打出。确认了返回信号名(并置 heavy_done), 没等到返回空串。

        代替内置的 heavy_click_forte(check_fun=self.lib_heavy_available): 那个函数在提示单帧读不到时就松手, run3 的 5 次长按
        分别只按了 0.03、0.07、0.18、0.69、0.95s, 只有 0.95s 那次打出。
        这里: 按下后至少按住 FORTE_HEAVY_MIN_HOLD 秒, 最长 FORTE_HEAVY_MAX_HOLD 秒, 松手后不按任何键继续等(T3 松手后重击照常打完,
        期间没有普攻), 直到看到下面任一信号或从按下起满 FORTE_HEAVY_CONFIRM_TIME_OUT 秒:
        - prompt_gone: 回路位置的枯霜提示消失(forte_prompt_gone), 云端要连续 2 帧;
        - ring_purple(仅云端): R 图标外圈由蓝变紫(得到归刃层数), 要连续 2 帧; 按下前外圈不是蓝色(上一轮留下了层数, 或颜色认不出)时不用。
          PC 不用这个信号(颜色范围只在云端录像上标定过), 只看 prompt_gone。
        T3 里两个信号在同一帧出现(按下后 2.7-2.9s)。整个过程不按 R。长按期间战斗结束抛异常时由 finally 松开鼠标。
        """
        # [team] R 外圈两种颜色的范围和判定线只在云端录像上标定过, PC 上没有验证, 所以 ring_purple 只在云端用; PC 只看提示消失
        ring_was_blue = self.task.is_browser() and self.lib_ring_color() == 'blue'
        need = 2 if self.task.is_browser() else 1
        gone = 0
        purple = 0
        signal = ''
        held = 0
        self.heavy_tries += 1
        self.logger.debug(f'hiyuki forte heavy start try {self.heavy_tries} ring_was_blue {ring_was_blue}')
        start = time.time()
        self.task.mouse_down()
        try:
            while time.time() - start < self.FORTE_HEAVY_CONFIRM_TIME_OUT:
                self.sleep(0.05)
                elapsed = time.time() - start
                if elapsed < self.FORTE_HEAVY_MIN_HOLD:
                    continue
                gone = gone + 1 if self.forte_prompt_gone() else 0
                purple = purple + 1 if ring_was_blue and self.lib_ring_color() == 'purple' else 0
                if gone >= need or purple >= need:
                    signal = '+'.join(name for name, count in (('prompt_gone', gone), ('ring_purple', purple)) if count > 0)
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
            self.logger.debug(f'hiyuki forte heavy confirmed by {signal} {self.heavy_confirm_at - start:.2f}s after press')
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

        run3 录像: 没有归刃层数时外圈是蓝色, 枯霜重击命中的同一帧变紫(T3 04:51:57.45); T1 一进大招态就是紫色(应是之前留下的层数)。
        外圈是紫色的两轮 lib2 末段伤害 173787 / 202708, 蓝色的两轮 112615 / 88496。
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

    def wait_lib2_energy(self, latest=0):
        """[team] 枯霜重击已确认打出、但出循环时 R 还没亮: 还在大招态就边普攻边再等最多 CONFIRMED_LIB2_WAIT 秒, 等到了由后面的兜底判定长按。

        latest > 0 时不超过这个墙钟时刻。重击没确认打出时不等, 与原来一样直接走兜底判定。
        """
        if self.heavy_confirm_at < 0 or not self.lib_permission or self.liberation_available() or not self.has_long_action2():
            return
        wait = self.CONFIRMED_LIB2_WAIT
        if latest > 0:
            wait = min(wait, latest - time.time())
        if wait > 0 and not self.task.wait_until(self.liberation_available, post_action=self.click, time_out=wait):
            self.logger.info(f'hiyuki liberation still not available {wait:.1f}s after the blade loop ended (heavy was confirmed)')

    def log_blade_turn(self, lib2_hold):
        """[team] 每轮大招态写一条 INFO 汇总, 下次跑完只看日志就能核对: 提示何时出现、重击按了多久、怎么确认的、lib2 何时开始长按。

        时间都是相对进入大招态(lib1 结束)的墙钟秒数; lib2_hold 为真表示此刻开始长按 lib2, 为假表示这一轮没放出。
        """
        if self.blade_start <= 0 or self.blade_logged:
            return
        self.blade_logged = True
        now = time.time()
        prompt = f'+{self.prompt_at - self.blade_start:.1f}s' if self.prompt_at >= 0 else 'never'
        if self.heavy_confirm_at >= 0:
            heavy = f'confirmed by {self.heavy_result} at +{self.heavy_confirm_at - self.blade_start:.1f}s'
        else:
            heavy = self.heavy_result if self.heavy_done else 'fallback:budget'
        if lib2_hold:
            lib2 = f'liberation hold started at +{now - self.blade_start:.1f}s (entry +{now - self.last_perform:.1f}s)'
        else:
            lib2 = f'liberation not cast, left blade loop at +{now - self.blade_start:.1f}s'
        self.logger.info(f'hiyuki blade turn: prompt seen at {prompt}, heavy held {self.heavy_held:.2f}s (tries {self.heavy_tries}), '
                         f'{heavy}, {lib2}')

    def cloud_confirm(self, check, confirm_time, click=True):
        # [team] 新增的识别容错: check() 为真直接返回 True; PC 上为假就返回 False (等同内置的单帧判断);
        # [team] 云端为假时在 confirm_time 秒内继续取帧复核 (click=True 时边普攻), 期间任意一帧为真都算真
        if check():
            return True
        if confirm_time <= 0 or not self.task.is_browser():
            return False
        return bool(self.task.wait_until(check, post_action=self.click if click else None, time_out=confirm_time))

    def wait_locked(self, time_out):
        """等到重新锁定敌人(has_long_action2 为真)再返回 True; 等满 time_out 仍未锁上返回 False。

        期间用 post_action=self.click 持续普攻——既维持/重新锁定敌人, 又不空转。
        用于重击/大招前: 避免在"敌人刚死、新敌未锁"的窗口里空放。
        """
        return bool(self.task.wait_until(self.has_long_action2, post_action=self.click, time_out=time_out))

    def post_lib_settle(self):
        """[team] 放完 lib2 后、切人前的 settle: PC 与内置一致, 固定等 POST_LIB_SETTLE。

        云端 hold_liberation 已经等到队伍界面回来(过场约 5.6s), settle 改为从松开 R 起算: 过场里早就过了这 0.5s 就不再空等,
        界面一回来就切人。run3(绯穗千队)里内置的 3s 等待 + 0.5s settle 都落在过场里, 实际也是界面回来的第一帧切走并带上变奏(4/4),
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
        # [team] 本轮大招态的汇总日志(INFO), 在开始长按 lib2 的这一刻写
        self.log_blade_turn(True)
        start = time.time()
        # [team] 长按期间 sleep 里的战斗检查可能抛"战斗结束"异常, 用 try/finally 保证一定松键 (原来的 send_key_up 移到 finally), 否则云端浏览器里大招键会一直按着
        try:
            while self.task.in_team()[0] and (self.liberation_available() or self.task.get_cd('liberation') <= self.HOLD_LIB_CD_WAIT) and time.time() - start < self.HOLD_LIB_TIME_OUT:
                if time.time() - start > last_click:
                    self.task.send_key_down(self.get_liberation_key())
                    last_click += 0.2
                self.sleep(0.05)
        finally:
            self.task.send_key_up(self.get_liberation_key())
        self.task.in_liberation = True
        # [team] 记下松键时刻; 云端等队伍界面回来的上限由 3s 放宽到 CLOUD_LIB2_TEAM_WAIT(界面一回来就返回, 不是固定多等), PC 不变。
        # run3(绯穗千队)长按 lib2 的过场从松键算起 5.6-5.7s, 只等 3s 时切人键有约 2s 按进过场(36 条 not in team while switching)
        self.lib2_release_time = time.time()
        self.task.wait_until(lambda: self.task.in_team()[0],
                             time_out=self.CLOUD_LIB2_TEAM_WAIT if self.task.is_browser() else 3)
        self.task.in_liberation = False
        self.add_freeze_duration(start, time.time() - start)
        self.logger.info(f'hold_liberation end {time.time() - start}')
        return True

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        if has_intro and current_char and current_char.char_name in {'char_linnai', 'char_lucilla'}:
            return SwitchPriority.MUST
        # [team] 固定 莫宁→琳奈→绯雪: 琳奈协奏没读满 (连招失败或云端漏读) 时也优先切回绯雪, 省掉内置在这种情况下可能多出的一次白切莫宁
        if current_char and current_char.char_name == 'char_linnai':
            return SwitchPriority.HIGH
        return super().get_switch_priority(current_char, has_intro, target_low_con)
