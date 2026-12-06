import time

# [team] 额外导入 SwitchPriority, 供 wait_suisui_lockout 判断穗穗是否可切
from src.char.BaseChar import BaseChar, CharType, SwitchPriority, get_default_buff_time


class Chisa(BaseChar):
    SUPPORT_ACTION_DURATION = 1.2
    SUPPORT_LONG_ACTION_DURATION = 10.0
    INTRO_NORMAL_ATTACK_DURATION = 2.0
    # [team] 电锯打完协奏仍未满时, 最多再补普攻的时长(秒); 满协奏离场才有延奏(提高霜渐上限+虚湮之线)
    POST_FORTE_CON_WAIT = 2.0
    # [team] 云端(浏览器)长按 E 后回路状态单帧误读的复核时长(秒), 仅 is_browser() 生效
    CLOUD_FORTE_RECHECK_TIME = 0.4
    # [team] 千咲打完时若穗穗的切入锁定只剩不到此时长(秒), 就留场普攻等它解锁再切(有上限), 保住 千咲→穗穗→绯雪 的顺序
    SUISUI_LOCK_WAIT_MAX = 3.0
    # [team] 本队新增的两段等待(电锯后补协奏、等穗穗解锁)共用的在场预算(秒, 从主循环开始计): 只能用预算的剩余部分,
    # 所以千咲单次在场的最坏时长与内置相同(只有电锯本身可能跨过 10s)
    SUPPORT_FIELD_BUDGET = SUPPORT_LONG_ACTION_DURATION
    # [team] 大招放出后此时长(秒)内不再尝试大招(她的大招 CD 约 25s): run3 里声骸和大招的冷却数字被 OCR 粘成一个,
    # 大招 CD 读成 0, 4 轮共 7 次"clicked liberation but no effect", 每次空等约 0.5s
    LIBERATION_GUARD_TIME = 20.0
    # [team] run4: 一次在场里大招最多按几次(只算按了没放出的)。大招判断现在排在"协奏满就切"之前, 图标误判成可用时不能每轮循环都去按、
    # 拖住离场; 按过这么多次没放出, 这次在场就不再按
    LIBERATION_MAX_TRIES = 2
    # [team] run4: 电锯和补普攻都打完后协奏只差一点(读数不低于 CON_ALMOST_FULL)时, 允许超出在场预算再普攻最多这么久(秒)把它补满。
    # C4 16:06:16 补完 2s 普攻时协奏读数 0.89→0.90(差约一成), 不带延奏切给穗穗, 穗穗那一轮走无变奏流程用了 17.25s(带变奏 8-11s)。
    # 门槛取 0.88: 读数一格是 1/72, 那次第一下读到的是 0.889
    CON_ALMOST_FULL = 0.88
    CON_ALMOST_FULL_EXTRA = 1.0
    # [team] 电锯里长按重击的时长(秒), 即内置 perform_forte 里的 3.5s; 长按 E 进电锯和"被点按 E 送进电锯"两条路径共用
    CHAINSAW_HEAVY_TIME = 3.5
    # [team] 云端电锯形态判定: 回路条下方那条横线在电锯形态下由米色变红。run3 录像(1080p 第 1012-1015 行)20 帧电锯画面红色占比
    # 0.87-0.93(上下偏 1px 仍有 0.66 以上), 进出电锯的 4 帧过渡画面 0.02-0.20, 千咲其余 60 帧在场画面都是 0.000
    CLOUD_CHAINSAW_LINE_COLOR = {'r': (170, 255), 'g': (0, 90), 'b': (0, 110)}
    CLOUD_CHAINSAW_LINE_PERCENT = 0.35

    def is_dps_config(self):
        return self.task and self.task.char_config.get("Chisa DPS")

    def get_char_type(self):
        if self.is_dps_config():
            return CharType.MAIN_DPS
        return super().get_char_type()

    def get_buff_time(self):
        if self.is_dps_config():
            return get_default_buff_time(CharType.MAIN_DPS)
        return super().get_buff_time()

    def do_perform(self):
        if self.is_dps_config():
            return self.do_dps_perform()
        return self.do_support_perform()

    def do_support_perform(self):
        # [team] 固定轴里千咲每轮都是铺垫位: 只要自身增益已过期就打完整流程(R→电锯→满协奏), 不再要求变奏入场;
        # 绯雪没满协奏/云端协奏漏读时内置只打 1.2s 就走, 会导致千咲延奏和穗穗变奏整轮落空
        needs_long_actions = not self.has_buff()
        if self.has_intro:
            self.continues_normal_attack(self.INTRO_NORMAL_ATTACK_DURATION)

        duration = (self.SUPPORT_LONG_ACTION_DURATION
                    if needs_long_actions else self.SUPPORT_ACTION_DURATION)
        if self.flying() and not self.liberation_available() and not self.resonance_available():
            self.wait_down()
        self.click_echo(time_out=0)

        start = time.time()
        # [team] run4: 这次在场里按了大招却没放出的次数
        lib_fails = 0
        while self.time_elapsed_accounting_for_freeze(start) < duration:
            self.cycle_start()
            # [team] run4: 大招判断提到"协奏满就切"之前。短访问(变奏入场普攻 2s 后协奏已满)时原来第一轮循环就切走, 轮不到大招:
            # C5 16:07:05、C6 16:07:53 的 R 都是满圈亮图标却没放。大招有过场、塔计时不走, 放完下一步就是下面的"协奏满就切"。
            # liberation_ready 的 20s 保护不变; 按了没放出最多 LIBERATION_MAX_TRIES 次, 不会拖住离场
            lib_tried = False
            if lib_fails < self.LIBERATION_MAX_TRIES and self.liberation_ready():
                lib_tried = True
                if not self.click_liberation(wait_if_cd_ready=0):
                    lib_fails += 1
            if self.is_con_full():
                # [team] 切人前先等穗穗的短暂锁定结束(最多约 3s, 且不超过剩余在场预算); 不再以 needs_long_actions 为前提:
                # 轮转快时千咲正处于自身增益期(短访问), 恰恰是最需要等这一两秒的情况
                self.wait_suisui_lockout(self.support_budget_left(start))
                return self.switch_next_char()
            # [team] 大招可用判定加本地保护(liberation_ready): 刚放完大招的 20s 内不再按 R; 仍是大招先于电锯。
            # run4: 大招本身挪到了上面, 这一轮按过大招就和原来一样不再做别的动作
            if lib_tried:
                pass
            # [team] 电锯触发改用 forte_ready(): 云端看 [E] 回路提示(find_e_forte), PC 仍是内置 is_forte_full。
            # run3 里白色占比 >0.08 只在单帧成立, 4 轮都落到下面的 click_resonance 把 E 点掉, 设计的"长按E+重击打满"0 次
            elif self.forte_ready():
                if self.perform_forte():
                    # [team] 电锯后协奏未满则补普攻到满(有上限, 且不超过剩余在场预算), 满了立刻离场把延奏交给穗穗。
                    # run4: 改走 fill_con_after_forte(), 多了"只差一点时再补最多 1s"
                    if needs_long_actions:
                        self.fill_con_after_forte(start)
                    break
            # [team] 云端兜底: [E] 提示漏检、E 已被点按掉而进入电锯形态时, 直接补长按重击(S1 电锯期间免打断), 之后与上面同样收尾
            elif self.in_chainsaw():
                self.logger.info('Chisa is in chainsaw without hold E, follow with held heavy')
                self.chainsaw_heavy()
                if needs_long_actions:
                    self.fill_con_after_forte(start)
                break
            elif self.click_resonance(time_out=0)[0]:
                pass
            else:
                self.click()
            self.cycle_sleep()

        # [team] 切人前先等穗穗的短暂锁定结束(最多约 3s, 且不超过剩余在场预算); 长/短访问都执行, 理由同上
        self.wait_suisui_lockout(self.support_budget_left(start))
        return self.switch_next_char()

    def fill_con_after_forte(self, start):
        """[team] run4: 电锯打完后补协奏。第一段与原来相同: 普攻到协奏满, 最多 POST_FORTE_CON_WAIT 秒且不超过剩余在场预算。

        新增第二段: 第一段结束时协奏仍没满、但读数不低于 CON_ALMOST_FULL, 就再普攻最多 CON_ALMOST_FULL_EXTRA 秒把它补满,
        这 1s 可以超出在场预算(满协奏离场才有延奏, 穗穗才是变奏入场; 见 CON_ALMOST_FULL 的说明)。读数更低时不补, 与原来一样离场。
        """
        self.continues_normal_attack(
            min(self.POST_FORTE_CON_WAIT, self.support_budget_left(start)), until_con_full=True)
        if self.is_con_full():
            return
        con = self.get_current_con()
        if con < self.CON_ALMOST_FULL:
            return
        self.logger.info(f'Chisa concerto {con:.2f} after the chainsaw, attack up to {self.CON_ALMOST_FULL_EXTRA}s more to fill it')
        self.continues_normal_attack(self.CON_ALMOST_FULL_EXTRA, until_con_full=True)
        self.logger.info(f'Chisa concerto after the extra attacks: {self.get_current_con():.2f}')

    def liberation_ready(self):
        """[team] 大招是否值得去按: 上次大招成功放出(last_liberation)后 LIBERATION_GUARD_TIME 秒内一律返回 False, 其余同内置判定。

        大招 CD 约 25s, 这 20s 内的"可用"只可能是冷却数字误读; PC 上同样成立, 所以不分环境。
        """
        if self.last_liberation > 0 and time.time() - self.last_liberation < self.LIBERATION_GUARD_TIME:
            return False
        return self.liberation_available()

    def forte_ready(self):
        """[team] 回路已满、可以长按 E 进电锯: PC 与内置一致(is_forte_full 白色占比)。

        云端(is_browser)改看 [E] 回路提示: run3 回放里提示出现的 8 帧得分 0.686-0.759(阈值 0.6), 千咲其余 76 帧最高 0.546;
        而白色占比在这 8 帧里只有 2 帧过线。长按 E + 重击是不可撤回的动作, 所以要求连续两帧都看到提示。
        """
        if not self.task.is_browser():
            return self.is_forte_full()
        if not self.task.find_e_forte():
            return False
        self.task.next_frame()
        return bool(self.task.find_e_forte())

    def chainsaw_line_percent(self):
        """[team] 回路条下方横线(3840x2160 下 x 1650-2160, y 2024-2032)里红色像素的占比。"""
        box = self.task.box_of_screen_scaled(3840, 2160, 1650, 2024, 2160, 2032, name='chisa_chainsaw_line',
                                             hcenter=True)
        return self.task.calculate_color_percentage(self.CLOUD_CHAINSAW_LINE_COLOR, box)

    def in_chainsaw(self):
        """[team] 仅云端: 是否已处于电锯形态(回路条下方横线变红)。PC 恒为 False, 行为同内置。

        要求队伍界面可见(过场画面没有这条线, 红色背景会误判)且连续两帧成立, 之后才会去长按重击。
        """
        if not self.task.is_browser():
            return False
        if self.chainsaw_line_percent() < self.CLOUD_CHAINSAW_LINE_PERCENT or not self.task.in_team()[0]:
            return False
        self.task.next_frame()
        return self.chainsaw_line_percent() >= self.CLOUD_CHAINSAW_LINE_PERCENT

    def support_budget_left(self, start):
        """[team] 本次在场预算(SUPPORT_FIELD_BUDGET, 从主循环起点 start 计, 已扣大招冻结)的剩余秒数, 不小于 0。"""
        return max(0.0, self.SUPPORT_FIELD_BUDGET - self.time_elapsed_accounting_for_freeze(start))

    def wait_suisui_lockout(self, max_wait):
        """[team] 穗穗满协奏离场后有 16s 切入锁定(治疗通用锁定 + 回路3锁定), 锁定期内千咲离场会被选人器直接送去绯雪, 跳过穗穗。

        绯雪 S0 居合 3 次后一轮很快, 千咲打完时这个锁定常常只差一两秒; 此时留场普攻等它解锁再切。
        只在剩余锁定时间不超过 SUISUI_LOCK_WAIT_MAX 且不超过 max_wait(调用方给的剩余在场预算)时才等, 等不到就不等;
        循环另有时间上限, 不会卡住。
        """
        max_wait = min(self.SUISUI_LOCK_WAIT_MAX, max_wait)
        suisui = next((char for char in self.task.chars if char and char.char_name == 'char_suisui'), None)
        if suisui is None or suisui.last_full_con_switch_time < 0:
            return
        remaining = suisui.HEALER_FULL_CON_SWITCH_LOCKOUT - suisui.time_elapsed_accounting_for_freeze(
            suisui.last_full_con_switch_time)
        if remaining <= 0 or remaining > max_wait:
            return
        self.logger.info(f'Chisa wait {remaining:.1f}s for Suisui switch lockout')
        start = time.time()
        while time.time() - start < remaining + 0.5:
            if (not suisui.healer_full_con_switch_locked()
                    and suisui.get_switch_priority(current_char=self, has_intro=True) > SwitchPriority.NO):
                break
            self.continues_normal_attack(0.2)

    def do_dps_perform(self):
        timeout = 2.5
        self.check_f_on_switch = True
        if self.has_intro:
            self.continues_normal_attack(0.8)
            timeout = 2.3
        if self.flying() and not self.liberation_available() and not self.resonance_available():
            self.wait_down()
        self.click_echo()
        start = time.time()
        under_liber = False
        while time.time() - start < timeout:
            if time.time() - start < 0.5 and self.click_liberation():
                start = time.time()
                under_liber = True
                timeout = 10
                self.sleep(0.2)
            if time.time() - start < 0.5 and not self.is_forte_full() and self.click_resonance()[0]:
                start = time.time()
                if timeout != 10:
                    timeout = 1.7
            if (under_liber or self.is_dps_config()) and self.is_forte_full() and self.perform_forte():
                self.check_f_on_switch = False
                return self.switch_next_char()
            self.click()
            self.check_combat()
            self.task.next_frame()
        self.switch_next_char()

    def perform_forte(self):
        if self.flying():
            self.wait_down()
        self.task.send_key(self.get_resonance_key(), down_time=1.2)
        # [team] 长按后"回路仍满(没进电锯)"的判定也改用 forte_ready(): 云端看 [E] 提示是否还在, PC 仍是内置 is_forte_full
        if self.forte_ready():
            # [team] 云端画面有延迟/重复帧: 回路仍显示为满时短暂复核, 确认没进电锯形态才放弃; PC 与内置一致直接返回
            if not (self.task.is_browser() and self.task.wait_until(
                    lambda: not self.forte_ready(), time_out=self.CLOUD_FORTE_RECHECK_TIME)):
                return False
        # [team] 3.5s 长按重击改走 chainsaw_heavy(): 动作与内置 heavy_attack(3.5) 相同, 只多了异常时也松开鼠标
        self.chainsaw_heavy()
        return True

    def chainsaw_heavy(self):
        """[team] 电锯里的长按重击: 动作和日志与内置 heavy_attack(CHAINSAW_HEAVY_TIME) 相同, 只是把松开鼠标放进 finally。

        这一版起千咲每轮都会真的按住 3.5s(run3 里是 0 次), Boss 正好在这期间倒下的机会大了很多; 内置写法在 sleep 抛出
        战斗结束异常时不会松开左键。PC 上同样成立。
        """
        self.check_combat()
        self.logger.debug('heavy attack start')
        self.task.mouse_down()
        try:
            self.sleep(self.CHAINSAW_HEAVY_TIME)
        finally:
            self.task.mouse_up()
        self.sleep(0.01)
        self.logger.debug('heavy attack end')
