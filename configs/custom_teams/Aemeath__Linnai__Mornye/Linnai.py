import time  # [team] 云端等蓄力就绪信号时给补 E 限频用; 每轮时间线日志也用

from src.char.BaseChar import BaseChar, SwitchPriority, forte_white_color

class Linnai(BaseChar):
    RES_CHECK_THRESHOLD = 0.6
    INTRO_RES_WAIT = 1.0
    AEMEATH_INTRO_RES_WAIT = 1.6
    # [team] 云端: 等待进入加速模式的窗口额外放宽(串流延迟 50~150ms + 模板分数偏低)
    TEAM_CLOUD_RES_WAIT_EXTRA = 0.6
    # [team] 云端: 蓄力就绪信号的"出现/消失"都要稳定这么久才采信, 防单帧误检乱按、单帧漏检提前松开蓄力
    TEAM_CLOUD_SETTLE = 0.12
    # [team] 离场前协奏已达到该比例但未满时, 最多再平 A TEAM_CON_TOP_UP_TIME 秒补满, 保证爱弥斯吃到变奏
    TEAM_CON_TOP_UP_RATIO = 0.7
    TEAM_CON_TOP_UP_TIME = 1.2
    # [team] 云端: 补刀后协奏读数达到该比例就按"带变奏"交棒。实跑里肉眼已满的协奏环只读到 0.75~0.93,
    # 16 轮只有 2 轮实时读到 1, 爱弥斯因此被当成无变奏入场
    TEAM_CLOUD_FREE_INTRO_CON = 0.75
    # [team] 云端: 等"蓄力就绪"信号(鼠标回路提示, 或锁定图标在多 1 个动作槽的位置 x≈1338)的总时长, 期间普攻、E 转好就补。
    # 第三次实跑(有录像)L3: 提示比原来的 2s 超时晚 0.29s 才出现, 之后亮了 10s 没用上; L1/L2 在 E 之后 0.6s 内出现
    TEAM_CHARGE_WAIT = 4.0
    # [team] 云端: 只认到 1 槽锁定图标、鼠标提示还没亮时, 再普攻这么久等提示亮起再按住(录像里提示晚 0.1~0.5s 亮)
    TEAM_CHARGE_PROMPT_WAIT = 0.6
    # [team] 云端: 蓄力按住的上限。录像里按住 1.8~1.95s: 约 0.5s 后图标移到 2 槽位置, 之后回路条抽干、速度表升到 120 提示才消失
    TEAM_CHARGE_HOLD_MAX = 3.0
    # [team] 云端: is_color_full(速度表指针到 120 的白色占比)的阈值。录像+实时日志: 指针在 120 时 0.017~0.047(31 次),
    # 不在时 <= 0.0076(93 次); 原阈值 0.06 在云端一次都没触发过, 那 1s 等待每轮都跑满
    TEAM_CLOUD_COLOR_FULL = 0.012
    # [team] 云端: 跳跃阶段(等空格提示消失)额外放宽的时间。速度表到 120 后不再白等 1s, 跳跃提前开始, 多留 1s 余量
    TEAM_CLOUD_JUMP_EXTRA = 1.0
    # [team] 云端: 琳奈认"鼠标回路提示"的最低模板分数。共享修复把云端 find_mouse_forte 的阈值从 0.6 降到了 0.5(别的角色的真提示只有 0.54~0.59),
    # 而琳奈的真提示在录像里是 0.72~0.81(25 帧); 加速模式下"E / 鼠标"连招提示里的鼠标图标(偏右 35px)有 0.546, 用 0.5 会把它当成蓄力就绪
    TEAM_MOUSE_PROMPT_MIN = 0.6
    # [team] 云端: 蓄力松手后最多等这么久"空格提示 + 2 槽图标"稳定出现就开始跳(原来固定 sleep 0.4)。
    # 第四次实跑录像 3/3: 松手后 0.06~0.1s 的那一帧速度表已是 120、空格提示和 2 槽图标都在; 没等到就和原来一样在 0.4s 后往下走
    TEAM_RELEASE_WAIT = 0.4
    # [team] 云端: 三跳后的第一踢("E / 鼠标"提示, 即空中攻击)按 E 的循环最多持续这么久。原来不限时, 第四次实跑 L1/L2 一直按了
    # 1.57/1.65s, 把落地后的普通 E 也按了出去; 录像里普通 E 放出后大招图标要暗约 1.5s(L1 16.8~18.0 三帧都是暗的)。
    # 这一踢的动作至少持续 0.8s, 0.5s 内的 E 只会触发这一踢, 按不出普通 E; 之后只点左键("E / 鼠标"提示里左键同样能触发)
    # [team] 复核第四次实跑的日志: 提示出现时 E 图标换成闪电图标、不显示 CD 数字(开场 E 的 6s CD 在 L1/L2 还剩 0.2~0.5s 时也照样踢出),
    # 触发后图标换回普通 E、剩余 CD 数字重新出现, click_resonance 就此结束。L3 的第一次"按出"其实是空按: 还剩 0.6s 的 CD 被单槽 OCR
    # 读成 0.0, 提示 0.2~0.3s 后才出现, 空中攻击是随后的左键触发的(这期间没有再发过 E)。所以这个窗口(从第一次按出算起)里 E 再显示可用
    # 就再按一次, 不只靠左键; 触发后 0.95s 内再按的 E 都放不出普通 E(L1 +0.72/+0.95s、L2 +0.97s 没放出, +1.18/+1.25s 才放出)
    TEAM_KICK_PRESS_TIME = 0.5
    # [team] 云端: 第一踢从按下到命中要 0.9~1.3s(第四次实跑 3 轮: 协奏在按下后 0.65~1.35s 之间从约 0.7 跳到约 0.9, Boss 同时掉血)。
    # 按下后至少等 TEAM_KICK_LAND_MIN; 之后协奏连续两次读数比起踢前高 TEAM_KICK_CON_RISE 且不低于 TEAM_KICK_CON_LANDED 就算命中;
    # 最多等到 TEAM_KICK_LAND_MAX(比观测到的最晚命中 1.35s 多留 0.35s, 只有协奏读数没认出上涨时才会等满)。
    # [team] 等满也没认出命中时不算命中(team_kick1_landed=False): 不抢按大招, 回到原来的"落地 → 第二踢 → 大招"(见 team_skip_second_kick)。
    # 第四次实跑 L1 的帧 155416_032: 大招图标已亮(触发后不到 0.8s)而 Boss 血量还没掉, 命中在其后 0.5s 内; 图标亮不能当成命中
    # TEAM_KICK_CON_LANDED: 3 轮命中前的读数最高 0.78、命中后最低 0.88; 加这条绝对下限是因为起踢那一刻特效会让读数偏低
    # (L2 有一帧 0.69 读成 0.53), 只看"比起踢前涨了多少"会把读数恢复当成命中
    TEAM_KICK_LAND_MIN = 1.0
    TEAM_KICK_LAND_MAX = 1.7
    TEAM_KICK_CON_RISE = 0.1
    TEAM_KICK_CON_LANDED = 0.84
    # [team] 云端: 第一踢命中后等大招图标亮起的时间上限(录像里三跳和这一踢期间大招图标是暗的, 命中的那一帧已经亮了, 3/3)
    TEAM_KICK_LIB_WAIT = 0.4
    # [team] 云端: 跳过第二踢回到 do_perform 时大招图标还暗着(挨打硬直时图标也会变灰)、又没有 CD 数字, 最多再等这么久让它亮起来,
    # 保证"每轮一次大招"不因为提前离场而丢; 原流程在这个位置本来就有约 1.3s 的落地等待
    # [team] 跳过第二踢的那一轮大招按了没放出时, 重按之前等图标亮起也用这个上限(见 do_perform 的 lib_retry)
    TEAM_SKIP_LIB_WAIT = 1.0
    # [team] 云端: 跳过第二踢的那一轮, 大招放完协奏仍没满时的补刀上限(其余情况仍是 TEAM_CON_TOP_UP_TIME)。
    # 2.0s 约等于原来"落地等待 + 第二个 E"的时长, 最坏情况不比原来慢
    TEAM_CON_TOP_UP_TIME_NO_KICK2 = 2.0
    # [team] 云端: 变奏入场的头 1s 里 E 一转好就先按出去(每 TEAM_INTRO_E_INTERVAL 至多按一次), 不等 1s 普攻打完。
    # 第四次实跑 3 轮都是入场 1.22~1.28s 才第一次按 E、按下就放出, 蓄力就绪信号固定在 E 之后 1.05~1.2s 出现
    TEAM_INTRO_E_INTERVAL = 0.3

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_heavy = 0
        # [team] 本轮大招是否已放出(每轮在 do_perform 里重置); 放出后同一轮不再按 r
        self.team_lib_cast_this_turn = False
        # [team] 云端等蓄力就绪信号时上一次补 E 的时间(限频用)
        self.team_charge_e_time = 0
        # [team] 本轮时间线(每轮在 do_perform 里重置): 入场时间 / 事件列表 / 本轮是否跳过了第二踢
        self.team_turn_start = 0
        self.team_events = []
        self.team_skipped_kick2 = False
        # [team] 本轮第一踢(空中攻击)是否已由协奏读数确认命中(每轮在 do_perform 里重置); 没确认就不走"跳过第二踢、马上放大招"的捷径
        self.team_kick1_landed = False

    def do_perform(self):
        # [team] 每轮重置"本轮大招已放出"标记
        self.team_lib_cast_this_turn = False
        # [team] 每轮重置时间线记录
        self.team_turn_start = time.time()
        self.team_events = []
        self.team_skipped_kick2 = False
        # [team] 每轮重置"第一踢已确认命中"标记
        self.team_kick1_landed = False
        # [team] 云端用两帧确认的 team_intro_in_accelerate, 这个分支会跳过整套蓄力, 不用单帧结果决定; PC 等同 check_res()
        if self.has_intro and self.team_intro_in_accelerate():
            self.continues_normal_attack(1.33)
        else:
            self.charge_heavy()
        # [team] 这里是否按过大招(只给下面跳过第二踢那一轮的重按用)
        lib_tried = False
        if self.liberation_available():
            # [team] 改用 team_click_liberation: 本轮已放出就不再按
            lib_tried = True
            self.team_click_liberation()
        elif self.team_skipped_kick2 and not self.team_lib_cast_this_turn and not self.has_cd('liberation'):
            # [team] 云端跳过了第二踢、大招还没放也不在 CD, 只是图标此刻是暗的: 点着左键等它亮起(上限 TEAM_SKIP_LIB_WAIT), 亮了就放
            if self.task.wait_until(self.liberation_available, post_action=self.click_with_interval,
                                    time_out=self.TEAM_SKIP_LIB_WAIT):
                lib_tried = True
                self.team_click_liberation()
        # [team] 跳过第二踢的那一轮(仅云端会有), 大招是在第一踢命中后的半空中按的; 前四次实跑都是落地后才按, 半空中按能否放出没验证过。
        # 云端 click_liberation 在图标暗了又亮起时立刻按"没放出"返回, 不会自己再按; 没放出且不在 CD 就点着左键等图标亮起
        # (上限 TEAM_SKIP_LIB_WAIT)再按一次, 只重按这一次。时间线里记 lib_retry, 第五次实跑可以直接看出半空中的 R 有没有被接受
        if lib_tried and self.team_skipped_kick2 and not self.team_lib_cast_this_turn and not self.has_cd('liberation'):
            self.team_note('lib_retry')
            if self.task.wait_until(self.liberation_available, post_action=self.click_with_interval,
                                    time_out=self.TEAM_SKIP_LIB_WAIT):
                self.team_click_liberation()
        # [team] 固定轴里爱弥斯靠琳奈的变奏开打: 协奏差一点没满时补几下普攻再切, 比空手切过去被弹回再转一轮划算
        if not self.is_con_full() and self.get_current_con() >= self.TEAM_CON_TOP_UP_RATIO:
            # [team] 本轮跳过了第二踢(云端): E 转好了先补一个, 补刀上限放宽到 TEAM_CON_TOP_UP_TIME_NO_KICK2; 其余情况与原来相同
            top_up_time = self.TEAM_CON_TOP_UP_TIME
            if self.team_skipped_kick2:
                top_up_time = self.TEAM_CON_TOP_UP_TIME_NO_KICK2
                if self.resonance_available():
                    self.send_resonance_key()
            self.continues_normal_attack(top_up_time, until_con_full=True)
            self.team_note('topup_end')
        # [team] 离场前记一条本轮时间线(不含随后的切人耗时)
        self.team_log_turn()
        # [team] 云端协奏环读数偏低: 补刀后读数仍 >= TEAM_CLOUD_FREE_INTRO_CON 就认为环已满, 按带变奏交给爱弥斯
        if self.team_cloud_con_almost_full():
            return self.switch_next_char(free_intro=True)
        return self.switch_next_char()

    def team_click_liberation(self):
        # [team] 一轮最多放出一次大招: 大招 CD 24.5s 比一轮长, 放出后同一轮再按只可能是 CD 被 OCR 漏读成 0 的空按
        # (第三次实跑 L1: 蓄力前放过大招, 双踢后又按了一次, 空等 0.6s)。没放出的尝试不占名额, 后面还可以再试
        if self.team_lib_cast_this_turn:
            return False
        if self.click_liberation():
            self.team_lib_cast_this_turn = True
            # [team] 时间线: 大招动画播完的时刻
            self.team_note('lib_end')
            return True
        return False

    def team_note(self, what):
        # [team] 记一条本轮事件(相对入场的墙钟秒), 只给离场前那条时间线日志用, 不参与任何判断
        self.team_events.append(f'{what}@{time.time() - self.team_turn_start:.1f}')

    def team_log_turn(self):
        # [team] 每轮离场前记一条 INFO, 下次实跑可以直接从日志核对站场时间: wall=墙钟站场, field=扣掉大招动画后的站场
        # (大招动画期间塔计时器暂停, field 约等于塔计时秒), 后面是各动作相对入场的墙钟时刻
        wall = time.time() - self.team_turn_start
        field = self.time_elapsed_accounting_for_freeze(self.team_turn_start)
        self.logger.info(f'Linnai team turn: wall {wall:.1f}s field {field:.1f}s (animation {wall - field:.1f}s), '
                         f'intro {int(bool(self.has_intro))} lib {int(self.team_lib_cast_this_turn)} '
                         f'kick2_skipped {int(self.team_skipped_kick2)} con_full {int(bool(self.is_con_full()))} | '
                         + ' '.join(self.team_events))

    def team_intro_attack(self):
        # [team] 蓄力前的 1s 普攻。PC: 与内置同一句。云端: 同样普攻满 1s(蓄力就绪信号的检测时机不变, 入场动画期间 HUD 不稳),
        # 但这 1s 里 E 一转好就先按出去, 让"E → 蓄力就绪"那 1.05~1.2s 和这 1s 重叠; E 按不出也没有损失, 后面的流程照旧会补
        if not self.task.is_browser():
            return self.continues_normal_attack(1)
        start = time.time()
        last_e = 0
        while time.time() - start < 1:
            now = time.time()
            if now - last_e >= self.TEAM_INTRO_E_INTERVAL and self.resonance_available():
                last_e = now
                self.team_charge_e_time = now
                self.send_resonance_key()
                self.team_note('intro_e')
            self.task.click()
            self.sleep(0.1)

    def team_shared_con_calibrated(self):
        # [team] 共享修复(BaseCombatTask 模块常量 CON_BROWSER_PARAMS: 云端按元素标定的协奏读数)是否已经合入、
        # 且包含琳奈自己的协奏环元素(该常量按 ring_index 取参数, 没列出的元素仍用旧读法)
        import src.task.BaseCombatTask as combat_module
        params = getattr(combat_module, 'CON_BROWSER_PARAMS', None)
        if not params:
            return False
        try:
            return self.ring_index in params
        except TypeError:
            return True

    def team_cloud_con_almost_full(self):
        # [team] 仅云端; 连续两帧读数都达到阈值才算, 不用单帧结果决定。真读到 1 时返回 False, 走原来的满协奏切人
        if not self.task.is_browser() or self.is_con_full():
            return False
        # [team] 共享的标定读数已合入时不再做"0.75 当满"的补偿, 直接信真实读数, 免得两层补偿叠加误判
        if self.team_shared_con_calibrated():
            return False
        if self.get_current_con() < self.TEAM_CLOUD_FREE_INTRO_CON:
            return False
        self.task.next_frame()
        con = self.get_current_con()
        if con < self.TEAM_CLOUD_FREE_INTRO_CON:
            return False
        self.logger.info(f'Linnai team: cloud con reads {con:.2f}, treat ring as full and hand over with intro')
        return True

    def team_intro_in_accelerate(self):
        # [team] 云端: 连续两帧都识别到加速模式才算, PC 行为与原 check_res() 相同
        if not self.check_res():
            return False
        if self.task.is_browser():
            self.task.next_frame()
            return bool(self.check_res())
        return True

    def charge_heavy(self):
        """攒满回路后蓄力重击; 攒满即放, 放完接 perform_under_intro。

        无论是否协奏入场都执行: Mornye 不满协奏切来时(has_intro=False)也要蓄力, 故不再用 has_intro 门控.
        """
        # [team] 改用 team_intro_attack(PC 等同原 continues_normal_attack(1); 云端这 1s 里 E 转好就先按)
        self.team_intro_attack()
        self.click_echo(time_out=0)
        # [team] 云端蓄力前不放大招: 实跑先放大招的 6 轮里 4 轮在 2s 内等不到回路提示(大招动画后 E 多半按不出),
        # 不先放的 8 轮只有 1 轮; 大招留到 perform_under_intro 末尾和 do_perform 离场前再放。PC 保持原样
        if not self.task.is_browser() and not self.is_con_full():
            # [team] 改用 team_click_liberation, 记下本轮已放出
            self.team_click_liberation()
        if self.task.is_browser():
            # [team] 云端走带"蓄力就绪"信号的流程; 下面的 PC 流程与内置逐行相同
            return self.team_cloud_charge_heavy()
        if not self.is_mouse_forte_full():
            self.click_resonance()
        self.task.wait_until(self.is_mouse_forte_full, post_action=self.click, time_out=2)
        self.task.mouse_down()
        if self.task.wait_until(lambda: not self.is_mouse_forte_full(), time_out=5):
            self.task.mouse_up()
            self.sleep(0.4)
            self.perform_under_intro()
        else:
            self.task.mouse_up()

    def team_one_slot_lock(self):
        # [team] 锁定图标在 box_target_enemy_long(比平时多 1 个动作槽, x≈1338)。录像确认这是琳奈"蓄力重击就绪"的 HUD
        # (多出的那个槽带鼠标提示), 不是加速模式; 琳奈在场的帧里该位置命中时分数 >= 0.93, 其余 <= 0.36, 阈值 0.6
        return self.find_target_status_in_box('box_target_enemy_long')

    def team_mouse_prompt(self):
        # [team] 云端的鼠标回路提示: 在 is_mouse_forte_full 的结果上再要求分数 >= TEAM_MOUSE_PROMPT_MIN(即共享修复之前的 0.6)。
        # find_one 返回的是分数最高的匹配, 所以等同于用 0.6 的阈值重找一次; 共享阈值本来就是 0.6 时这层判断不起作用。PC 不受影响
        box = self.is_mouse_forte_full()
        if box and self.task.is_browser() and box.confidence < self.TEAM_MOUSE_PROMPT_MIN:
            self.logger.debug(f'Linnai team: mouse prompt score {box.confidence:.2f} < {self.TEAM_MOUSE_PROMPT_MIN}, ignored')
            return None
        return box

    def team_charge_ready(self):
        # [team] 云端的"蓄力就绪": 鼠标回路提示亮, 或锁定图标在 1 槽位置。两个信号取并集: 1 槽图标比鼠标提示早 0.1~0.5s 出现,
        # 按住后约 0.5s 图标移到 2 槽位置, 鼠标提示要到回路条抽干才消失; 并集从就绪到蓄力打完中间不断
        # [team] 鼠标提示改用 team_mouse_prompt(分数 >= 0.6): 0.5~0.6 的非提示画面不算就绪, 也不会拖住松手
        if self.team_mouse_prompt():
            return True
        return bool(self.team_one_slot_lock())

    def team_charge_wait_action(self):
        # [team] 等就绪信号期间一直普攻; E 转好了就补一个(只发一次按键、每 0.5s 至多一次, 不进 click_resonance 的循环,
        # 以免那里面的等待挡住信号检测)
        now = time.time()
        if now - self.team_charge_e_time > 0.5 and self.resonance_available():
            self.team_charge_e_time = now
            self.send_resonance_key()
        self.click()

    def team_cloud_charge_heavy(self):
        # [team] 云端蓄力流程(按第三次实跑录像改): 原流程只等鼠标回路提示 2s, 超时也照样按下鼠标, 结果 0.19s 就松开(L3),
        # 就绪状态随后亮了 10s 没用上。现在: 1) 鼠标提示或 1 槽锁定图标任一出现都算就绪, 总共等 TEAM_CHARGE_WAIT, 期间普攻、E 转好就补;
        # 2) 没等到信号就不按鼠标, 直接回 do_perform 走离场逻辑; 3) 等到后按住, 直到两个信号都消失并稳定 TEAM_CLOUD_SETTLE
        # (此时回路条抽干、速度表到 120), 上限 TEAM_CHARGE_HOLD_MAX。不在图标刚移到 2 槽位置时就松手: 录像里那一刻速度表才 37,
        # 还在随按住上涨, 提前松手可能充不满
        if self.team_intro_in_accelerate():
            # [team] 已经在加速模式(2 槽, 两帧确认): 就绪信号不会再出现, 不白等 TEAM_CHARGE_WAIT, 直接接跳踢
            # (内置流程在这种情况下空按一下鼠标后也是走到 perform_under_intro)
            self.logger.info('Linnai team: already in accelerate mode, skip the charge')
            return self.perform_under_intro()
        if not self.team_charge_ready():
            self.click_resonance()
        if not self.task.wait_until(self.team_charge_ready, post_action=self.team_charge_wait_action,
                                    time_out=self.TEAM_CHARGE_WAIT, settle_time=self.TEAM_CLOUD_SETTLE):
            self.logger.info('Linnai team: charge ready signal never showed, skip charged heavy')
            return
        # [team] 这里和下面等提示亮起都用 team_mouse_prompt(分数 >= 0.6)
        by_prompt = bool(self.team_mouse_prompt())
        if not by_prompt:
            # [team] 只有 1 槽图标: 鼠标提示还是暗的, 再普攻一小会儿等它亮起再按住; 没亮也照样按(1 槽图标本身就是就绪信号)
            by_prompt = bool(self.task.wait_until(self.team_mouse_prompt, post_action=self.click,
                                                  time_out=self.TEAM_CHARGE_PROMPT_WAIT))
        self.logger.info(f'Linnai team: charge ready by {"mouse prompt" if by_prompt else "1-slot lock only"}, hold heavy')
        # [team] 时间线: 开始按住的时刻
        self.team_note('hold')
        self.task.mouse_down()
        released = self.task.wait_until(lambda: not self.team_charge_ready(), time_out=self.TEAM_CHARGE_HOLD_MAX,
                                        settle_time=self.TEAM_CLOUD_SETTLE)
        self.task.mouse_up()
        # [team] 时间线: 松手的时刻
        self.team_note('release')
        if not released and not self.check_res():
            # [team] 按到上限就绪信号还在、也没进加速模式: 这次蓄力没打出, 不再空等加速模式
            self.logger.info('Linnai team: charged heavy hold hit the limit without accelerate mode, give up this turn')
            return
        # [team] 原来这里固定 sleep(0.4)。录像里松手后 0.1s 内速度表已到 120、空格提示和 2 槽图标都已出现(3/3),
        # 改成等"空格提示 + 2 槽图标"稳定 TEAM_CLOUD_SETTLE 就往下走, 最多等 TEAM_RELEASE_WAIT(=原来的 0.4s);
        # 两个条件就是 perform_under_intro 里起跳前要看的东西, 提前确认不改变起跳的判定
        self.task.wait_until(lambda: self.is_forte_full() and self.check_res(), time_out=self.TEAM_RELEASE_WAIT,
                             settle_time=self.TEAM_CLOUD_SETTLE)
        self.perform_under_intro()

    def perform_under_intro(self):
        if not self.wait_for_accelerate_ready():
            self.logger.debug(f'Linnai fails entering accelerate mode!')
            return False
        self.task.wait_until(lambda: self.is_color_full() or self.is_con_full(), post_action=self.click,
                                     time_out=1)
        # [team] 云端跳跃阶段多给 TEAM_CLOUD_JUMP_EXTRA: 上面的等待在云端现在能提前结束, 跳跃比以前早开始; PC 仍是 3s
        jump_time_out = 3 + (self.TEAM_CLOUD_JUMP_EXTRA if self.task.is_browser() else 0)
        # [team] 云端: 空格提示"消失"要稳定 TEAM_CLOUD_SETTLE 才算三跳打完, 防压缩视频单帧漏检提前结束跳跃(那样后面的空中攻击就没了);
        # 三跳打完到"E / 鼠标"提示出现本来就有 0.13~0.6s, 这 0.12s 基本落在那段等待里。PC 保持原样(-1=默认)
        jump_settle = self.TEAM_CLOUD_SETTLE if self.task.is_browser() else -1
        # [team] 时间线: 起跳的时刻
        self.team_note('jump')
        if self.task.wait_until(lambda: not self.is_forte_full(),
             post_action=self.task.jump, time_out=jump_time_out, settle_time=jump_settle):
        
            # [team] 改用 team_first_kick(PC 等同原来的 wait_until(click_resonance); 云端按出后等到这一踢命中)
            if self.team_first_kick():
                # [team] 云端: 第一踢命中后协奏已满, 或大招还没放且可放 → 不等第二踢, 直接回 do_perform 放大招、切人
                if self.team_skip_second_kick():
                    return True
                self.wait_after_resonance_kick()
                second_kick = False

                def click_second_resonance():
                    nonlocal second_kick
                    if self.is_con_full():
                        return True
                    second_kick = self.click_resonance()[0]
                    return second_kick

                self.task.wait_until(click_second_resonance, post_action=self.click, time_out=3)
                if second_kick:
                    # [team] 时间线: 第二踢按出的时刻
                    self.team_note('kick2')
                    self.wait_after_resonance_kick()
        # [team] 改用 team_click_liberation: 本轮已放出就不再按
        if not self.is_con_full() and self.team_click_liberation():
            self.task.wait_until(self.is_con_full, post_action=self.click_with_interval, time_out=1.2) 
        return True

    def team_first_kick(self):
        # [team] 三跳之后的第一踢("E / 鼠标"提示的空中攻击: 伤害约 10 万, 也是全队谐度破坏增幅的来源)。
        # PC: 与内置同一句。云端(第四次实跑 3 轮的帧和日志): 这一踢从按下到命中 0.9~1.3s; 原流程 L1/L2 在 click_resonance 里
        # 一直按 E 到命中后的普通 E 也放出(1.57/1.65s), 再落地等待 1.3s、等第二踢, 到放大招共 2.9~3.6s, 而协奏在第一踢命中时已约 0.9。
        # 现在: 1) 按 E 的循环限时 TEAM_KICK_PRESS_TIME; 2) 之后只点左键等命中(协奏连续两次读数达到命中线, 见 TEAM_KICK_CON_LANDED),
        #    至少等到按下后 TEAM_KICK_LAND_MIN、最多到 TEAM_KICK_LAND_MAX。没按出时返回 False, 与原流程一样跳过踢击
        # [team] 3) 按 E 的窗口内 E 再显示可用就再按(第一次可能是空按); 4) 有没有确认命中记在 team_kick1_landed, 没确认时后面不抢按大招
        if not self.task.is_browser():
            return self.task.wait_until(lambda: self.click_resonance()[0], post_action=self.click, time_out=2)
        if self.team_lib_cast_this_turn or self.has_cd('liberation'):
            # [team] 大招本轮已放过或在 CD(三跳期间大招图标本来就是暗的, 所以这里看 CD 数字而不是图标亮不亮):
            # 第一踢之后还得靠落地后的普通 E 和第二踢补协奏, 这种情况保持原来的按法(一直按到普通 E 也放出), 不比原来慢
            return self.task.wait_until(lambda: self.click_resonance()[0], post_action=self.click, time_out=2)
        # [team] 起踢前的协奏读数取连续两帧里较高的一个(特效会让单帧读数偏低), 直接读画面、不写入 current_con
        con_before = self.task.get_current_con()
        self.task.next_frame()
        con_before = max(con_before, self.task.get_current_con())
        pressed = [0]

        def press_kick():
            clicked, duration, _ = self.click_resonance(time_out=self.TEAM_KICK_PRESS_TIME)
            if clicked:
                pressed[0] = time.time() - duration
            return clicked

        if not self.task.wait_until(press_kick, post_action=self.click, time_out=2):
            return False
        self.team_events.append(f'kick1@{pressed[0] - self.team_turn_start:.1f}')
        con = con_before
        landed_con = min(1, max(con_before + self.TEAM_KICK_CON_RISE, self.TEAM_KICK_CON_LANDED))
        rise_reads = 0
        # [team] 起踢前协奏已经读满时量不出"上涨"(命中线也是 1, 一过 TEAM_KICK_LAND_MIN 就会被当成命中), 这种情况不拿协奏判命中,
        # 等满 TEAM_KICK_LAND_MAX; 协奏已满时第二踢本来就没用, team_skip_second_kick 仍会按"协奏已满"跳过
        con_measurable = con_before < 1
        # [team] 窗口内再按 E 的次数和上次按 E 的时刻(见 TEAM_KICK_PRESS_TIME 的说明), 每 0.2s 至多一次, 与 click_resonance 里按 E 的节奏相同
        e_again = 0
        last_e = time.time()
        while time.time() - pressed[0] < self.TEAM_KICK_LAND_MAX:
            now = time.time()
            if now - pressed[0] >= self.TEAM_KICK_LAND_MIN:
                con = self.task.get_current_con()
                rise_reads = rise_reads + 1 if con_measurable and con >= landed_con else 0
                if rise_reads >= 2:
                    break
            elif now - pressed[0] < self.TEAM_KICK_PRESS_TIME and now - last_e >= 0.2 and self.resonance_available():
                # [team] 还在按 E 的窗口里、E 又显示可用(提示这时才出现, 或者第一次按键被丢了): 再按一次, 不只靠左键触发
                last_e = now
                e_again += 1
                self.send_resonance_key()
            self.click_with_interval()
            self.task.next_frame()
        # [team] 记下这一踢有没有确认命中, team_skip_second_kick 据此决定能不能马上放大招
        self.team_kick1_landed = rise_reads >= 2
        self.team_events.append(f'kick1_{"landed" if rise_reads >= 2 else "waited"}+{time.time() - pressed[0]:.2f}s'
                                f'(con {con_before:.2f}>{con:.2f} e_again {e_again})')
        return True

    def team_skip_second_kick(self):
        # [team] 仅云端。第一踢已确认命中之后: 协奏已满, 或本轮大招还没放且图标可放 → 返回 True,
        # perform_under_intro 直接结束, do_perform 接着放大招(实测大招给 0.14~0.25 协奏, 第一踢后协奏约 0.9, 放完即满)、切人。
        # 大招放不了且协奏没满时返回 False, 继续走原来的"落地 → 第二踢 → 等协奏"
        if not self.task.is_browser():
            return False
        lib_pending = not self.team_lib_cast_this_turn and not self.has_cd('liberation')
        # [team] 大招图标在这一踢的动作里是暗的, 给它 TEAM_KICK_LIB_WAIT 亮起来, 期间继续点左键
        # [team] 只有第一踢确认命中(team_kick1_landed)才走这条捷径: 大招图标比命中早亮, 等满了 TEAM_KICK_LAND_MAX 还没认出命中时
        # 马上按 R 可能抢在空中攻击命中之前把它打断(这一踢约 10 万伤害, 也是谐度破坏增幅的来源)
        if lib_pending and self.team_kick1_landed and self.task.wait_until(
                self.liberation_available, post_action=self.click_with_interval, time_out=self.TEAM_KICK_LIB_WAIT):
            self.team_skipped_kick2 = True
            return True
        if self.is_con_full():
            # [team] 协奏已满: 第二踢没有用处了; 大招图标若只是暂时暗着, do_perform 里还会再等一次
            self.team_skipped_kick2 = True
            return True
        if lib_pending and self.team_kick1_landed:
            # [team] 大招放不了(多半是能量不够)且协奏没满: 把原流程里第一踢之后紧接着按出的普通 E 补上, 再照旧走 落地 → 第二踢
            if self.resonance_available():
                self.send_resonance_key()
            self.team_note('lib_dark')
        elif lib_pending:
            # [team] 第一踢没确认命中且协奏没满: 不按 R 也不补 E(普通 E 同样可能打断还在飞的空中攻击), 直接回原来的
            # "落地等待(约 1.3s, 期间只点左键) → 第二踢 → 大招", 大招最早也在起踢 3s 之后才按
            self.team_note('kick1_unconfirmed')
        return False

    def wait_after_resonance_kick(self):
        self.sleep(0.3)
        self.wait_down()

    def wait_for_accelerate_ready(self):
        """等待琳奈入场后的目标状态稳定，避免特效遮挡导致一帧误判。"""
        if self.check_res():
            return True
        time_out = self.INTRO_RES_WAIT
        if self.has_intro and self.check_outro() in {'char_aemeath'}:
            time_out = self.AEMEATH_INTRO_RES_WAIT
        if self.task.is_browser():
            # [team] 云端放宽等待窗口, 超时仍会正常返回 False, 不会卡住
            time_out += self.TEAM_CLOUD_RES_WAIT_EXTRA
        return self.task.wait_until(self.check_res, post_action=self.click_with_interval, time_out=time_out)

    def get_target_names(self):
        if hasattr(self.task, 'get_target_names'):
            return self.task.get_target_names()
        return 'has_target', 'no_target'

    def find_target_status_in_box(self, box_name):
        try:
            box = self.task.get_box_by_name(box_name)
            return self.task.find_best_match_in_box(box, list(self.get_target_names()),
                                                    threshold=self.RES_CHECK_THRESHOLD)
        except Exception as e:
            self.logger.debug(f'Linnai check res skipped {box_name}: {e}')
            return None

    def check_res(self):
        if not self.task.in_team_and_world():
            return False

        best = self.find_target_status_in_box('target_box_long2')
        if self.task.is_browser():
            # [team] 云端只认 target_box_long2(多 2 个动作槽, x≈1242)为加速模式。box_target_enemy_long(多 1 个槽, x≈1338)
            # 经录像确认是"蓄力重击就绪"而不是加速模式, 改由 team_charge_ready 用作蓄力触发信号(触发来源记在 info 日志里),
            # 这里不再探测它
            self.logger.debug(f'check res {best}')
            return best
        if not best:
            best = self.find_target_status_in_box('box_target_enemy_long')
        if not best:
            try:
                best = self.task.find_one('target_box_short', threshold=self.RES_CHECK_THRESHOLD)
            except Exception as e:
                self.logger.debug(f'Linnai check res skipped target_box_short: {e}')
                best = None
        self.logger.debug(f'check res {best}')
        return best

    def is_color_full(self):
        box = self.task.box_of_screen_scaled(5120, 2880, 2846, 2602, 2889, 2690, name='color_full', hcenter=True)
        white_percent = self.task.calculate_color_percentage(forte_white_color, box)
        self.logger.debug(f'forte_color_percent {white_percent}')
        if self.task.is_browser():
            # [team] 这个框在速度表右端: 指针打到 120(满速)时指针的白色落在框里。云端指针被压缩得更细, 用云端阈值
            return white_percent > self.TEAM_CLOUD_COLOR_FULL
        return white_percent > 0.06

    def on_combat_end(self, chars):
        self.switch_other_char()

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # Mornye 离场就强制切 Linnai
        if current_char and current_char.char_name == 'char_moning':
            return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)
