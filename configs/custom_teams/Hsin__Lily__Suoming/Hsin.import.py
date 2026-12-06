import time

import numpy as np

from src.Labels import Labels
from src.char.BaseChar import BaseChar, SwitchPriority


class Hsin(BaseChar):
    # [team] 锁暝(非DPS)放完大招到切人的判定窗口(秒): 窗口内由锁暝送出的变奏视为同奏免费变奏, 心返回 MUST
    UNISON_HANDOFF_WINDOW = 3.0
    # [team] 仅云端: H2 确认后等二段R图标(hsin_lib2)的时间(秒, 墙钟), 取代第1版的"5秒宽限+不看图标就按r". 实测 7 次成功都是 H2 确认后 1.5~2.1 秒界面回来时图标已经在; 4 次失败界面回来时 R 是带紫圈的白狐图标(形态切换键, 每按一次切一次形态并进 1.5 秒冷却, 20 次"按了无效"里 18 次是它, 另外 2 次是 16:00:36 二段R图标上按键迟到的一次和 16:13:10 的 R1). 到点还没有图标就回去普攻, 白狐标记保留. PC 不用这个值: PC 保留内置的 after_heavy 流程(见 lib)
    H2_LIB2_WAIT = 3.0
    # [team] 二段R放出的判定: 按键后队伍界面消失至少这么久才算(实测 7 次真二段R过场 4.36~4.51 秒; 16:09:42 把 H2 自己的 1.31 秒动画当成了二段R, 白狐标记被误清)
    LIB2_MIN_ANIMATION = 2.5
    # [team] 二段R按键节奏. 云端: 图标还在才补按, 每次至少隔 0.7 秒, 最多按 3 次, 最后一次按键后等过场最多 1.5 秒(实测按下到过场通常 0.39~0.75 秒; 刚切进场的 16:09:46 那次从第一下算起 1.01 秒); PC: 沿用内置节奏(图标还在就每 0.1 秒一次, 最后等 0.4 秒), 按键最多 15 次
    CLOUD_LIB2_PRESS_INTERVAL = 0.7
    CLOUD_LIB2_PRESS_LIMIT = 3
    CLOUD_LIB2_CONFIRM_WAIT = 1.5
    PC_LIB2_PRESS_INTERVAL = 0.1
    PC_LIB2_PRESS_LIMIT = 15
    PC_LIB2_CONFIRM_WAIT = 0.4
    # [team] 云端: 重击至少按住这么久才认可"图标消失", 防止压缩/丢帧的瞬时漏检被当成重击已打出
    CLOUD_HEAVY_MIN_HOLD = 0.5
    # [team] 云端: 重击按住等待图标消失的上限(PC 仍用内置传入的 1.2 秒), 抵消画面延迟
    CLOUD_HEAVY_TIME_OUT = 1.8
    # [team] 白狐待收尾标记的保险过期时间(秒, 墙钟): 实测 R1 放出 131 秒后白狐仍在, 游戏内上限未知, 到点就退回"按新一形态处理"
    WHITE_FOX_EXPIRE = 180.0
    # [team] 云端: 一形态R图标(hsin_lib1)的阈值. 回放里干净的一形态图标 0.805~0.945(可放的亮图标 0.938/0.945), 被特效遮挡的 0.61~0.78, 白狐图标不超过 0.31; PC 仍用内置 0.7
    CLOUD_LIB1_THRESHOLD = 0.8
    # [team] 每隔这么久核对一次"场上还是不是自己"、白狐标记和自己的血量(秒)
    FIELD_CHECK_INTERVAL = 0.5
    # [team] 靠标记接上白狐收尾的回合里的兜底E: 没看到强化E提示、但E键上没有冷却数字时, 每隔 INTERVAL 秒最多补按一轮, 每轮最多按 PRESS_TIME 秒(不连按到 2 秒); 带变奏进场先等 INTRO_DELAY 秒(实测 04:58:24 变奏动画里 1.7 秒的E都没生效)
    FOX_PLAIN_E_INTERVAL = 3.0
    FOX_PLAIN_E_PRESS_TIME = 0.5
    FOX_PLAIN_E_INTRO_DELAY = 1.5
    # [team] 第6版: 拆回合后带变奏进场(Hsin-2)时, 第一轮兜底E照旧; 之后轮到兜底E而画面上已是柱状回路(见 pillar_count, 连续两帧读到至少 PILLAR_MIN 根)就不按, 改成普攻. 依据(run6): 7 次这样的进场第一帧就是 8 根柱子; 核对过的 3 次里第二轮兜底E期间亮柱都停住 0.6~1.1 计时秒(23:35:44.339~45.358 停在 4 根, 23:36:48.199~49.241 停在 3 根, 23:41:40.435~41.492 停在 3 根; 没按兜底E的 23:42:36~39 每 0.5 秒亮 1 根以上, 没有停), H2 和二段R 压在两个 8 秒增益图标消失的边上(图标是什么增益没有核实). 第一轮要不要也去掉没有证据, 保留. 假设不成立时退回原做法: 柱子读不到(横条期、读法失效)就照旧按; 进场后超过 FOX_PLAIN_E_PILLAR_HOLD 秒 H2 还没出来也恢复兜底E(正常 8.0~10.5 秒出 H2; 23:40:30 被 Boss 打飞那次 12.6 秒). 靠标记续接的回合(没拆、无变奏)和强化E提示那条路不受影响
    FOX_PLAIN_E_PILLAR_HOLD = 12.0
    # [team] 第6版: 柱状回路的读法(只在云端 1920x1080 录像上标定过, 按画面尺寸缩放; 仅云端启用, 不用模板). 8 根金色柱子中心在 x=824+36*i, 上下两段 y=964~983、998~1017. 金色像素 = 红 >= 170 且 红-蓝 >= 50 且 绿-蓝 >= 25. 一根柱子算数: 中心左右 8 像素内金色占比 >= PILLAR_FILL_MIN, 并且比左右两个空隙(柱间中点左右 4 像素)的占比高 PILLAR_FILL_OVER 以上. 离线核对(run6 全部帧): 7 次 Hsin-2 进场从第 1~2 帧起到按 H2 一直读到 7~8 根(偶尔一帧被特效盖住读成 0~5); 心一形态和白狐横条期 149 帧全是 0; 锁暝、莉莉在场 420 帧和另一支队伍 445 帧没有一帧读到 6 根以上. run4(没有同奏)里横条期是 0, 按了强化E的下一帧变成 8
    PILLAR_X0 = 824
    PILLAR_PITCH = 36
    PILLAR_BANDS = ((964, 984), (998, 1018))
    PILLAR_GOLD_RED = 170
    PILLAR_GOLD_OVER_BLUE = 50
    PILLAR_GREEN_OVER_BLUE = 25
    PILLAR_FILL_MIN = 0.30
    PILLAR_FILL_OVER = 0.15
    PILLAR_MIN = 6
    # [team] 靠标记接上收尾的回合: 进场后这么久(带变奏再加 FOX_PLAIN_E_INTRO_DELAY)内必须看到白狐的画面证据(强化E提示 / H2 图标 / 二段R图标), 否则清标记走一形态流程. 16:11:57 那回合其实已回到一形态(H1 图标全程亮着, R 是形态切换键), 旧校验只认一形态R图标和R冷却数字, 18.5 秒都没发现. 已知代价: "H2 打过、二段R还没解锁就离场"之后再进场, 画面上三种证据都没有(R 是形态切换键), 图标若没在这段时间内出现, 标记同样会被清掉, 那个回合按一形态的 6/12 秒预算打(会按普通 E 和声骸); 二段R不会因此丢: 主循环开头看到二段R图标就放, 不看标记. 柱状期被换下再回来、这段时间内没出 H2 图标时也一样(第3次实跑 run3 里提示、H2 分别是进场后 4.6、5.6 秒才出现的)
    FOX_VALIDATE_TIME = 3.0
    # [team] 仅云端(只在云端录像上有依据, PC 上到点即走, 与内置相同): 一形态回合到点时, 如果 H1 已经打过(R1 只差冷却)且R冷却数字不超过这么多秒, 就留在场上等它转好再放 R1, 最多多留 冷却+R1_WAIT_MARGIN 秒. 依据: 16:00:49 那回合 H1 在 5.8 秒打出, 12 秒到点时R只差 0.2 秒, 切给锁暝 1.76 秒再切回来才放 R1(晚了约 3 秒); 16:10:59、16:14:44 两回合只差 0.9/1.5 秒就会重演. 没打过 H1 时不等: 实测 3 个无变奏 6 秒回合(15:58:37、15:59:52、16:09:57)R冷却虽短, 但 H1 没打, 冷却转完R也是暗的. 设为 0 可关闭
    R1_WAIT_MAX_CD = 6.0
    R1_WAIT_MARGIN = 1.0
    # [team] 队伍栏小血条读数(仅云端启用, 只在云端 1920x1080 录像上标定过; PC 一律返回"读不到", 行为与之前相同). 坐标按 1080p 写, 运行时按画面尺寸缩放: 血条芯两行 y=288~289、上沿一行 y=287, x=1757~1834, 每个角色往下 132 像素. 填充段三通道都 >=170(实测 208~232), 空槽三通道都 <=85(实测 36~58)且上沿比芯亮 20 以上(实测亮 45~80, 用来和过场里的暗画面区分). 满血读数 0.974(两端是圆角)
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
    # [team] 读数不超过这个值按"阵亡"处理: 阵亡是全空的槽(0); 正好 1 血时也是全空(实测 16:01:02~16:01:09, 当时有保命效果把血锁在 1), 画面上分不开, 都不该被切上场. 第3版初稿把 16:01:01~16:01:25 整段都当成 1 血, 其实 16:01:10 起她有 1195~2569 血(6.9%~14.8%), 血条是红色的一小段, 现在读成 0.04~0.13(那一段 26 帧里 22 帧; 另外 4 帧被特效盖住仍读成 0), 不再算阵亡
    PARTY_HP_DEAD = 0.02
    # [team] 低血线(占满血的比例)
    PARTY_HP_LOW = 0.2
    # [team] 低血时不接无变奏切入最多持续这么久(秒, 墙钟, 从第一次拒绝算起); 到点放行, 血量读回低血线以上之前不再拒绝第二次. 只在莉莉此刻切得上来时才拒绝(见 low_hp_bench), 所以拒绝期间选择器选的是莉莉. 莉莉一个回合约 12~16 秒, 进场约 4~5 秒时给全队回约一半血(实测 0.40→0.91、0.27→0.80、0.24→0.77)
    LOW_HP_BENCH_MAX = 30.0
    # [team] 在场低血提前收手的最短间隔(秒): 莉莉没把血抬上来时也不会连着反复让位
    LOW_HP_EXIT_COOLDOWN = 20.0
    # [team] 自己的血条上一次读得出时是不是"阵亡"读数; 血条暂时读不到(过场刚结束等)时沿用它, 读到非空血就清掉. 三个文件都定义了这个属性, 队友之间互相读取
    hp_down = False
    # [team] 轴结构开关(三个文件里写同一个值): '4R' = 新结构(莉莉 → 锁暝R → 心①一形态打到 R1 就切 → 锁暝②回路E长按 → 心②白狐收尾放二段R → 莉莉); 'legacy' = 第3版的合并流程(心一个回合里打完两个形态). 除了这个开关引出的分支, 旧流程的代码原样保留. 默认 'legacy': run4 录像里心放完 R1 后锁暝头像外一次白圈都没有(9/9), 这个账号现在拆不了回合, 4R 没有结构收益; 第3版的修复也还没在游戏里跑过, 先单独验证它. 要试 4R: 先进游戏确认心的共鸣模式是"同奏", 再把三个文件里的 'legacy' 都改成 '4R'. 三个文件的值不一致时一律按 legacy 走(见 team_4r); 4R 只在云端生效, PC 始终是 legacy
    TEAM_STRUCTURE = '4R'
    # [team] 三个文件的开关不一致时每场战斗只警告一次(见 team_4r); 战斗重置时清掉
    structure_warned = False
    # [team] 4R: R1 放出后要不要先在画面上看到"可带变奏切人"的白圈(队伍栏里锁暝头像外的那一圈)才拆回合. 依据(run4 录像): 锁暝放完R后白圈 8/8 出现(头像圈评分 0.33~0.61); 心带变奏进场后放的 9 次 R1, 之后 5 秒内锁暝头像的评分一直不超过 0.14, 一次白圈都没有 —— 技能说明写的"同奏模式下 R1 给心 5 秒同奏"在这个账号的录像里没有发生(最可能是心的共鸣模式不在"同奏", 需进游戏确认). 没有同奏时拆回合只会把二段R往后拖一个锁暝回合, 所以默认必须看到白圈才拆, 看不到就留在场上按旧流程打完(不会比旧流程差). 设为 False = 不看画面, 只要是锁暝R送进来的回合就拆; 审查结论: 不要把 False 当默认值用, 没有同奏时它每轮都把二段R往后拖一个锁暝回合. 日志里没有出现过 "Hsin-1 split: ... ring on Suoming=True" 就说明 4R 一次都没拆, 没有结构收益
    SPLIT_NEEDS_RING = True
    # [team] 4R: 锁暝放完R到她离场不超过这么久(秒)才算"锁暝R送进来的同奏回合"(实测 0.5~2.9 秒)
    UNISON_ENTRY_WINDOW = 4.0
    # [team] 4R: 白狐收尾打完时如果莉莉的梦乡封锁还差不超过这么久(秒)才放行, 心就留在场上普攻等她(不按重击, 把 H1 留给下一次带变奏进场), 免得循环被打乱. 依据: 莉莉放完梦乡 25 秒内不接变奏切入(内置规则, 切回会丢掉摇篮曲增益); 4R 一轮里莉莉离场到心收尾结束, 按框架扣除过场后的计时估计是 23~33 秒, 可能差几秒. 超过这个值就不等, 交给通用选择器(与旧流程相同)
    LILY_WAIT_MAX = 6.0
    # [team] 4R: R1 过场结束后最多等这么久(秒)看白圈, 期间照常普攻; 两帧达标就算有. 实测锁暝R后过场结束的第一帧(+0.09 秒)白圈就在
    UNISON_RING_WAIT = 1.2
    # [team] 第6版: 上一行从 0.8 改成 1.2, 并要求两个达标帧至少相隔 UNISON_RING_GAP 秒. 依据(run6 九次 R1 后的 31 帧, 新读法): 过场结束的那一帧圈还在淡入(0.15~0.17, 三次), 之后 0.16 秒起都在 0.24 以上; 有一帧被黄色特效整片盖住(23:33:14.190, 0.04). 看到圈就立刻返回, 加长的 0.4 秒只在"连着几帧读不出"时才用得上, 期间照常普攻. 同奏圈在过场结束后还能看到 4.4~4.9 秒(23:42:28.071~23:42:32.131 九帧都有, 32.663 没了), 切人本身约 1.1~1.9 秒, 1.2+1.9 仍在窗口内. 相隔 0.2 秒的依据: 两次录像里心在场的约 1000 帧中有 5 帧画面上没有圈却达标(23:36:49.241、23:39:07.323、23:41:43.029、15:58:40.097、16:09:36.825, 都是一条横向亮线从头像上沿划过, 评分 0.22~0.29, 其中 3 帧旧读法也达标), 都是孤立的单帧, 相邻的录像帧(隔 0.5 秒)没有一次连着达标
    UNISON_RING_GAP = 0.2
    # [team] 头像白圈的读法(只在云端 1920x1080 录像上标定过, 按画面尺寸缩放; 4R 只在云端生效, PC 上用不到这套读法): 以头像中心(第一个角色 x=1795 y=252, 每个角色往下 132 像素)为圆心、半径 44±3 像素的 72 个方向上, 有一个像素三通道都 >= 185 且比里外各 6 像素处亮 35 以上就算这个方向有圈; 评分 = 有圈的方向占比. 有白圈的 6 段共 67 帧中位数 0.34~0.50, 没有白圈时不超过 0.14(头像自己的边缘约 0.11)
    # [team] 第6版: 上面的"三通道"改成"红、绿两个通道"(见 portrait_ring_score). 同奏模式下 R1 之后锁暝头像外的圈是金色的(蓝通道不够亮), 旧读法在 run6 的 31 个有圈帧上只有 8 帧达标(0.04~0.28, 中位 0.18), 23:42:28 那次只有一帧达标所以没拆; 新读法 26 帧达标(中位 0.28). 白圈三通道都亮, 新读法在每个方向上都不比旧读法严, 所以白圈的评分只会相同或更高. run4 九次没有同奏的 R1 之后, 新读法最高 0.15(旧 0.14). 阈值不变
    UNISON_RING_MIN = 0.22
    UNISON_RING_X = 1795
    UNISON_RING_Y = 252
    UNISON_RING_R = 44
    UNISON_RING_BRIGHT = 185
    UNISON_RING_OVER = 35
    # [team] 4R: 拆回合后再进场, R1 放出不超过这么久(秒, 墙钟)时跳过"3 秒内必须看到白狐证据"那条校验(刚放的 R1, 形态不会错; 同奏变奏直接进柱状期时既没有强化E提示, H2 图标也要 5~8 秒后才出)
    SPLIT_FOX_FRESH = 45.0
    # [team] 4R: 上一回合是拆出去的(split_pending)、这次带变奏带白狐标记进场时, "到点没看到白狐证据就清标记"的期限(秒). 只在拆回合之后用: R1 刚放不久(SPLIT_FOX_FRESH 内)时直接认可白狐, 这个期限用不上; 它管的是拆出去之后隔了很久才回来的情况(例如中间被莉莉、锁暝多打了一轮). 技能说明写同奏模式下白狐形态的变奏直接进柱状期, 这时没有强化E提示, H2 图标要普攻 5.6~8.1 秒后才出(实测同回合流程里强化E到 H2 的间隔); 不进柱状期时强化E提示实测是进场后 4.6 秒. 没拆过的回合(包括 4R 下看不到白圈的回合)仍用第3版的 3+1.5 秒: 16:11:57 的误续接就是"带变奏、带标记、没拆"这种进场, 审查指出初稿把它也放宽到 10 秒是倒退
    FOX_VALIDATE_TIME_4R_INTRO = 10.0
    # [team] 4R: 交接指定(三个文件都有这两个属性, 互相读取): 离场的人在按切人键前把 team_pin 设成下一个人的 char_name, 被指定的人在 get_switch_priority 里返回 MUST; 每回合开头清空, 超过 TEAM_PIN_WINDOW 秒失效
    TEAM_PIN_WINDOW = 12.0
    team_pin = ''
    team_pin_at = 0.0
    # [team] 4R: 心拆回合(R1 后切给锁暝)的时刻; 锁暝靠它认出"这是第二个回合(Suoming-2)". 每回合开头清零
    team_split_at = 0.0
    # [team] 4R: 这场战斗里是否真的拆过回合(三个文件都有这个属性, 莉莉读它). 拆过之后莉莉离场才固定交给锁暝; 没拆过(看不到白圈)时莉莉照旧走通用选择器, 这样"不拆"的 4R 与 legacy 只差锁暝等协奏那一处. 战斗重置时清掉
    team_split_seen = False
    # [team] 第6版: 4R 的 Hsin-1 开场对照(只在"锁暝R送进来、可拆"的回合生效, 其余回合和 legacy 不变). 'current' = 现在的开场(E、声骸、普攻混着来); 'basic' = H1 提示出来之前只普攻, 不按 E 和声骸; 'ab' = 每场里这种回合第 1、3、5… 次用 current, 第 2、4、6… 次用 basic. 依据(run6 23:36:19 那回合, 没有核实原因): 回路 32 格, 按 E、声骸、E 的 3.1 秒只涨 5 格, 随后只有普攻的 1.1 秒涨了 8 格; 社区轴写的也是"普攻到 100 → 重击"(working/run4/reference.md 第 151 行). 是不是普攻本身涨得快从帧上分不开, 所以先对照, 不直接换. 每回合记两行 INFO: 用的哪种开场、进场到按下 H1 的秒数. H1 → R1 → 拆回合的顺序不变; basic 下每一轮循环照样先看 R1, 不会比现在晚放
    HSIN1_OPENING = 'ab'
    # [team] 第6版: basic 开场的两个上限(秒). 进场后 BOUND 秒 H1 提示还没出来就放弃, 恢复 E 和声骸(现在的开场是进场后 4.3~4.7 秒按下 H1, 一次 5.2; basic 到 4.0 秒还没出就说明它不比现在快). H1 打出后到 R1 放出之间也只普攻, 最多 AFTER_H1 秒(实测 H1 按下后 1.4~1.7 秒 R1 亮; 这段不按 E 和声骸是怕打断 H1 动画末尾的那一击, 23:36:26.587 的 339303; 会不会打断没有核实, 现在的开场在这段也只有普攻, 因为 E 和声骸之前已经用掉了)
    HSIN1_BASIC_BOUND = 4.0
    HSIN1_BASIC_AFTER_H1 = 3.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # [team] 4R 的回合内状态: 本回合是不是锁暝R送进来的(可拆)、R1 后是否决定拆、拆不拆只判一次、上一回合是不是拆出去的(跨回合)、白圈最高评分、本回合放过的招式(只用于日志)、段名、是否低血让位
        self.split_armed: bool = False
        self.split_now: bool = False
        self.split_checked: bool = False
        self.split_pending: bool = False
        # [team] 4R: 本回合是不是拆回合之后的那次进场(Hsin-2, 进场时 split_pending 为真且白狐标记有效). 只有这种回合离场时才指定莉莉、才在场上等莉莉的封锁; 没拆的回合离场走通用选择器, 与 legacy 相同
        self.split_turn: bool = False
        self.unison_ring_best: float = 0.0
        self.turn_cast: list = []
        self.turn_segment: str = ''
        self.retreated: bool = False
        self.lib2_cast_this_turn: bool = False
        self.finisher_start: float | None = None
        self.finisher_e_sent: bool = False
        self.h2_completed: bool = False
        self.h2_guard_until: float = 0.0
        # [team] H2 确认的时间点, 用于等二段R图标(见 H2_LIB2_WAIT)
        self.h2_done_at: float = 0.0
        # [team] 白狐待收尾: R1 放出后置位, 二段R放出后清除, 跨回合保留(do_perform 不重置)
        self.white_fox_pending: bool = False
        self.white_fox_since: float = 0.0
        # [team] 本回合的收尾逻辑是不是靠上面的标记接上的(而不是本回合自己放的 R1)
        self.white_fox_resumed: bool = False
        # [team] 连续几次看到"现在其实是一形态"的画面证据
        self.first_form_hits: int = 0
        # [team] 上次核对场上角色的时间, 以及本回合是否被游戏换下场
        self.field_check_at: float = 0.0
        self.displaced: bool = False
        # [team] 上一轮兜底E的时间(见 FOX_PLAIN_E_INTERVAL)
        self.fox_plain_e_at: float = 0.0
        # [team] 续接校验: 本回合是否已看到白狐的画面证据, 以及校验期限(见 FOX_VALIDATE_TIME)
        self.fox_validated: bool = False
        self.fox_validate_until: float = 0.0
        # [team] H1 是否已经打过而 R1 还没放(跨回合保留, R1/二段R放出或战斗重置时清除), 以及本回合等 R1 冷却的截止时间(见 R1_WAIT_MAX_CD)
        self.h1_done: bool = False
        self.r1_wait_until: float = 0.0
        # [team] 低血量: 在场连续读到低血的次数、上次提前收手的时间、无变奏拒绝的起点、这一次低血是否已经用过拒绝
        self.low_hp_hits: int = 0
        self.low_hp_exit_at: float = 0.0
        self.low_hp_bench_since: float = 0.0
        self.low_hp_bench_spent: bool = False
        # [team] 本回合最近一次对着二段R图标按 r 的时间, 以及之后连续几次看到一形态的R(见 lib2_slipped_out)
        self.lib2_pressed_at: float = 0.0
        self.lib2_slip_hits: int = 0
        # [team] 第6版: 本回合按过/跳过几轮兜底E, 以及"超时恢复兜底E"是否已记过日志(见 FOX_PLAIN_E_PILLAR_HOLD)
        self.fox_plain_e_count: int = 0
        self.fox_plain_e_skipped: int = 0
        self.fox_plain_e_resumed: bool = False
        # [team] 第6版: Hsin-1 开场对照(见 HSIN1_OPENING): 可拆回合的累计次数(战斗重置时清零)、本回合用的开场('' 表示不是可拆回合)、basic 的截止时刻、是否已放弃、进场到按下 H1 的秒数(-1 表示还没按)
        self.opening_turns: int = 0
        self.opening: str = ''
        self.basic_until: float = 0.0
        self.basic_gave_up: bool = False
        self.h1_hold_after: float = -1.0
        # [team] 第6版: 看圈那一次读了几帧、几帧达标、用了多久(只用于日志)
        self.unison_ring_note: str = ''
        # [team] 第6版(收尾): 连续几个可拆回合因为锁暝低血没拆、其中第一次的时刻(只用于日志, 见 suoming_too_low)
        self.low_split_turns: int = 0
        self.low_split_since: float = 0.0

    def reset_state(self):
        super().reset_state()
        # [team] 战斗重置(重新读队伍, 含阵亡后的重置)时清掉白狐标记, 免得带进下一场; 误清的代价只是退回旧逻辑
        if self.white_fox_pending:
            self.logger.info('Hsin white fox pending cleared: combat reset')
        self.white_fox_pending = False
        # [team] 跨回合的 H1 标记和低血量记录同样不带进下一场
        self.h1_done = False
        self.low_hp_exit_at = 0.0
        self.low_hp_bench_since = 0.0
        self.low_hp_bench_spent = False
        self.hp_down = False
        # [team] 4R 的跨回合量同样不带进下一场
        self.split_pending = False
        self.team_pin = ''
        self.team_split_at = 0.0
        self.team_split_seen = False
        self.structure_warned = False
        # [team] 第6版: 开场对照每场从 current 开始
        self.opening_turns = 0
        self.low_split_turns = 0

    def skip_combat_check(self):
        if self.h2_guard_until and time.time() >= self.h2_guard_until:
            self.logger.info('Hsin H2 protection expired; resume combat checks')
            self.h2_guard_until = 0.0
        return self.h2_guard_until > 0

    def do_perform(self):
        self.lib2_cast_this_turn = False
        self.finisher_start = None
        self.finisher_e_sent = False
        self.h2_completed = False
        self.h2_guard_until = 0.0
        # [team] 每回合清空 H2 确认时间
        self.h2_done_at = 0.0
        # [team] 每回合重置的只有这几个"本回合"量; white_fox_pending、h1_done 和低血量的拒绝计时故意不在这里重置
        self.white_fox_resumed = False
        self.first_form_hits = 0
        self.field_check_at = time.time()
        self.displaced = False
        self.fox_validated = False
        self.fox_validate_until = 0.0
        self.r1_wait_until = 0.0
        self.low_hp_hits = 0
        self.lib2_pressed_at = 0.0
        self.lib2_slip_hits = 0
        # [team] 4R: 每回合开头清掉上一回合留下的交接指定和拆回合时刻, 判定本回合能不能拆(只看进场这一刻, 见 split_entry); legacy 下 split_armed 恒为假, 下面多出来的分支都走不到
        turn_start = time.time()
        entered_with_intro = self.has_intro
        self.team_pin = ''
        self.team_split_at = 0.0
        self.split_now = False
        self.split_checked = False
        self.split_turn = False
        self.unison_ring_best = 0.0
        self.turn_cast = []
        self.turn_segment = 'Hsin-1'
        self.retreated = False
        self.split_armed = self.split_entry()
        # [team] 第6版: 每回合重置兜底E计数和开场对照的本回合量; 只有可拆回合才选开场(legacy 下 split_armed 恒为假, opening 恒为空, 下面新增的分支都走不到)
        self.fox_plain_e_count = 0
        self.fox_plain_e_skipped = 0
        self.fox_plain_e_resumed = False
        self.unison_ring_note = ''
        self.basic_until = turn_start + self.HSIN1_BASIC_BOUND
        self.basic_gave_up = False
        self.h1_hold_after = -1.0
        self.opening = self.pick_opening() if self.split_armed else ''
        self.logger.debug(f'Hsin perform start: has_intro={self.has_intro}')
        try:
            self.perform_everything()
        finally:
            self.h2_guard_until = 0.0
        # [team] 4R: 只在拆回合之后的那次进场(split_turn)里, 白狐阶段打过且不是低血让位/被换下场时, 离场前看一眼莉莉的封锁, 只差几秒就在场上等她(见 wait_for_lily). 没拆的回合不等, 与 legacy 相同
        # [team] 第6版: 没拆、一个回合里打完两个形态(unsplit_done)的回合也一样处理
        if (self.team_4r() and (self.split_turn or self.unsplit_done()) and not self.displaced and not self.split_now
                and not self.retreated and (self.lib2_cast_this_turn or self.finisher_start is not None)):
            self.wait_for_lily()
        # [team] 被游戏换下场时不再切人: 游戏已经替我们换好了, 再按切人键就是一回合切两次. 当前角色标记和切人记账已在 left_field 里交接, 战斗循环会直接跑场上那个人的代码. 这是本队对"do_perform 以恰好一次 switch_next_char 结束"这条约定唯一的有意例外
        if self.displaced:
            self.logger.info('Hsin perform end: left the field without a switch key, no switch_next_char')
            return
        # [team] 4R: 拆回合 —— R1 刚放完、画面上有白圈(或关掉了白圈校验): 指定锁暝, 带同奏免费变奏切出去, 白狐标记留给下一次进场(Hsin-2). 这里仍然只切一次
        if self.split_now:
            self.split_pending = True
            self.team_split_seen = True
            self.team_split_at = time.time()
            self.team_handoff(Labels.char_suoming)
            self.log_team_turn(turn_start, entered_with_intro, 'split to Suoming with the Unison intro')
            self.switch_next_char(free_intro=True)
            return
        # [team] 4R: 拆回合之后的那次进场(split_turn)里白狐阶段打过(放没放出二段R都一样)就回到循环开头, 指定莉莉; 莉莉在梦乡封锁里返回 NO 时选择器自己落到锁暝. 其余情况都不指定, 沿用通用选择器(与旧流程相同): 没拆的回合(看不到白圈、一个回合打完两个形态)、一形态没打到 R1 就到点、低血让位. 审查指出初稿在没拆的回合里也指定莉莉, 会把 run4 里 16:09:51、16:13:40 那种"心 → 锁暝(变奏进场, 回路E长按; 16:13:42 那次打掉约 10% Boss 血) → 莉莉"的顺序改成"心 → 莉莉 → 锁暝", 而原来的顺序没有问题, 新顺序也没实测过
        # [team] 第6版: 没拆、本回合自己放了 R1 又放出二段R(unsplit_done)的回合现在也指定莉莉, 和 Hsin-2 一样回到循环开头. 依据(run6 23:42:49): 那次没拆, 通用选择器把心的变奏给了锁暝(reason=intro_unbuffed_subdps; 当时莉莉的优先级是 200, 切得上来), 锁暝的R在冷却、能量也没满, 只打了回路E长按, 协奏 0.94 离场, 心无变奏空打 6 秒, 莉莉一直没轮到, 锁暝从 0.93 掉到 0.28 后阵亡. 莉莉还在梦乡封锁里时她自己返回 NO, 选择器照旧落到锁暝(与之前相同). 上面"没拆的回合不指定"的说法从这一版起只适用于没放出二段R的回合; run4 那种"心 → 锁暝 → 莉莉"的顺序在 4R 下不再出现, legacy 不变
        if self.team_4r():
            unsplit = self.unsplit_done()
            if ((self.split_turn or unsplit) and (self.lib2_cast_this_turn or self.finisher_start is not None)
                    and not self.retreated):
                self.team_handoff(Labels.char_lily)
            self.log_team_turn(turn_start, entered_with_intro,
                               'low hp retreat' if self.retreated else
                               (('to Lily after an unsplit turn' if unsplit else 'to Lily') if self.team_pin
                                else 'generic selector'))
        self.logger.debug(f'Hsin switch_next_char start: lib2_cast={self.lib2_cast_this_turn}')
        self.switch_next_char()
        self.logger.debug('Hsin switch_next_char end')

    def team_4r(self) -> bool:
        # [team] 结构开关的唯一读取点. 4R 生效要同时满足: 本文件写的是 '4R'; 在云端(头像白圈、锁暝等协奏的依据都只来自云端录像, PC 始终走 legacy, 行为与第3版相同); 三个队友的 TEAM_STRUCTURE 都是 '4R'. 只改了一两个文件时整队按 legacy 走并警告一次, 不会跑出"心拆回合、锁暝却按旧流程打"的混合轴. 本文件是 'legacy' 时第一行就返回, 旧流程不多做任何事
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

    def team_char(self, char_name):
        # [team] 按 char_name 找队友对象(找不到返回 None)
        for char in self.task.chars:
            if char is not None and char is not self and char.char_name == char_name:
                return char
        return None

    def team_handoff(self, char_name):
        # [team] 4R: 指定下一个上场的人(见 TEAM_PIN_WINDOW); 对方阵亡/被封锁时它自己返回 NO, 指定不生效, 选择器照常从其余人里选
        self.team_pin = char_name
        self.team_pin_at = time.time()

    def pinned_to_me(self, current_char) -> bool:
        # [team] 4R: 场上的人是否刚把下一个指定为自己
        return (self.team_4r() and current_char is not None
                and getattr(current_char, 'team_pin', '') == self.char_name
                and 0 <= time.time() - getattr(current_char, 'team_pin_at', 0.0) < self.TEAM_PIN_WINDOW)

    def log_team_turn(self, turn_start, entered_with_intro, exit_note):
        # [team] 4R: 每回合一行 INFO —— 段名、扣除已记录过场(大招过场、变奏停顿)后的时长、墙钟时长、放了什么、怎么离场. 实跑后按这一行核对每段的时长和招式
        self.logger.info(
            f'team_turn structure={self.TEAM_STRUCTURE} segment={self.turn_segment} '
            f'dur={self.time_elapsed_accounting_for_freeze(turn_start):.1f}s wall={time.time() - turn_start:.1f}s '
            f'intro={entered_with_intro} cast={"+".join(self.turn_cast) or "none"} '
            f'white_fox_pending={self.white_fox_pending} ring={self.unison_ring_best:.2f} exit={exit_note}'
            # [team] 第6版: 开场对照、兜底E、三个人的队伍栏血量读数(心/锁暝/莉莉 按队伍位置)
            f' opening={self.opening or "-"} h1_hold={self.h1_hold_after:.1f}s '
            f'plain_e={self.fox_plain_e_count}+skip{self.fox_plain_e_skipped} hp={self.hp_note()}')

    def hp_note(self) -> str:
        # [team] 第6版: 队伍栏三条血条此刻的读数(按队伍位置 1/2/3), 读不到写 n/a; 只用于日志
        return '/'.join('n/a' if value is None else f'{value:.2f}'
                        for value in (self.party_hp_raw(index) for index in range(3)))

    def unsplit_done(self) -> bool:
        # [team] 第6版: 本回合没拆、自己放了 R1(不是靠标记续接的)又放出了二段R —— 两个形态在一个回合里打完. 这种回合离场时和 Hsin-2 一样交给莉莉(见 do_perform)
        return (not self.split_turn and not self.split_now and not self.white_fox_resumed
                and self.finisher_start is not None and self.lib2_cast_this_turn)

    def pick_opening(self) -> str:
        # [team] 第6版: 可拆回合进场时选一次开场(见 HSIN1_OPENING); 写错的值按 current 处理
        self.opening_turns += 1
        mode = self.HSIN1_OPENING
        if mode == 'ab':
            mode = 'basic' if self.opening_turns % 2 == 0 else 'current'
        variant = 'basic' if mode == 'basic' else 'current'
        self.logger.info(f'Hsin-1 opening={variant} (HSIN1_OPENING={self.HSIN1_OPENING}, armed turn '
                         f'{self.opening_turns} of this fight)')
        return variant

    def basic_opening(self) -> bool:
        # [team] 第6版: 这一轮循环是不是只普攻(不按 E 和声骸). 只在 basic 开场、R1 还没放、没到截止时刻时成立; 到点放弃时记一行 INFO, 之后与 current 完全相同
        if self.opening != 'basic' or self.finisher_start is not None:
            return False
        if time.time() < self.basic_until:
            return True
        if not self.basic_gave_up:
            self.basic_gave_up = True
            self.logger.info(f'Hsin-1 opening=basic gave up {time.time() - self.last_perform:.1f}s after entry '
                             f'(H1 done={self.h1_done}, R1 not out): E and echo allowed again')
        return False

    def split_entry(self) -> bool:
        # [team] 4R: 本回合能不能在 R1 后拆. 条件全部在进场这一刻判定: 结构是 4R、带变奏进场、不在白狐待收尾、上一个离场的是锁暝且她的R刚放完(同奏送进来的, 见 UNISON_ENTRY_WINDOW)、锁暝不是 DPS 模式. 其余情况(锁暝R没好、莉莉送进来、无变奏)本回合不拆, 整个回合按旧流程打 —— 这就是"锁暝R没好"时的降级: 与旧流程完全相同
        if not self.team_4r() or not self.has_intro or self.white_fox_pending:
            return False
        suoming = self.team_char(Labels.char_suoming)
        if suoming is None or suoming.is_main_dps:
            return False
        for char in self.task.chars:
            if char is not None and char is not self and char is not suoming:
                if char.last_switch_time > suoming.last_switch_time:
                    return False
        armed = (suoming.last_liberation > 0
                 and 0 <= suoming.last_switch_time - suoming.last_liberation < self.UNISON_ENTRY_WINDOW)
        if armed:
            self.logger.info(f'Hsin-1 armed: entered with the Unison intro, Suoming left '
                             f'{suoming.last_switch_time - suoming.last_liberation:.1f}s after her R')
        return armed

    def wait_for_lily(self):
        # [team] 4R: 拆回合之后的那次进场(Hsin-2)里, 白狐阶段打完(二段R放出或到点)后、离场前调用. 莉莉的梦乡封锁还差一点(不超过 LILY_WAIT_MAX 秒)才放行时, 留在场上普攻到放行为止; 每 0.5 秒重新问一次, 有界. 不等的情况: 莉莉不在队里/读成阵亡、封锁还早、自己低血(红血不在场上多站)、被游戏换下场. 期间不按重击和R(这时R是一形态的, H1 留给下一次带变奏进场, 那时有变奏的攻击加成)
        lily = self.team_char(Labels.char_lily)
        lock_remaining = getattr(lily, 'team_lock_remaining', None)
        if lily is None or lock_remaining is None or getattr(lily, 'hp_down', False):
            return
        start = time.time()
        waited = False
        while time.time() - start < self.LILY_WAIT_MAX:
            intro = bool(self.is_con_full())
            remaining = lock_remaining(intro)
            if remaining <= 0:
                break
            if remaining > self.LILY_WAIT_MAX - (time.time() - start):
                self.logger.info(f'Hsin tail: Lily locked for {remaining:.1f}s more (intro={intro}), not waiting')
                return
            hp = self.party_hp(self.index)
            if hp is not None and hp < self.PARTY_HP_LOW:
                return
            if self.left_field():
                return
            waited = True
            # [team] 等的时候二段R图标亮了(白狐期能量刚好攒满)就照常放, 不因为在等莉莉而漏掉
            if not self.lib2_cast_this_turn and self.task.find_one(Labels.hsin_lib2, threshold=0.7):
                self.cast_lib2()
            poll = time.time()
            while time.time() - poll < self.FIELD_CHECK_INTERVAL:
                self.check_combat()
                self.click(interval=0.1)
                self.task.next_frame()
        if waited:
            self.turn_cast.append(f'wait-Lily-{time.time() - start:.1f}s')
            self.logger.info(f'Hsin tail: stayed {time.time() - start:.1f}s until Lily could take the field')

    def portrait_ring_score(self, index):
        # [team] 队伍栏第 index 个头像外"可带变奏切人"白圈的评分(0~1), 画面不可用返回 None. 读法和标定见 UNISON_RING_MIN 的注释
        frame = self.task.frame
        if frame is None or len(frame.shape) != 3:
            return None
        height, width = frame.shape[:2]
        scale_x, scale_y = width / 1920, height / 1080
        if width < 640 or height < 360:
            return None
        center_x = self.UNISON_RING_X * scale_x
        center_y = (self.UNISON_RING_Y + self.PARTY_HP_SLOT_DY * index) * scale_y
        angles = np.arange(72) * (2 * np.pi / 72)
        cos, sin = np.cos(angles), np.sin(angles)
        gap = 6 * scale_x
        hit = np.zeros(72, dtype=bool)
        for offset in range(-3, 4):
            radius = (self.UNISON_RING_R + offset) * scale_x
            points = []
            for r in (radius, radius - gap, radius + gap):
                x = np.rint(center_x + r * cos).astype(int)
                y = np.rint(center_y + r * sin).astype(int)
                if x.min() < 0 or y.min() < 0 or x.max() >= width or y.max() >= height:
                    return None
                # [team] 第6版: 只取绿、红两个通道(画面是 BGR): 金圈和白圈都认(见 UNISON_RING_MIN 的注释)
                points.append(frame[y, x, 1:3].astype(np.int16))
            ring = points[0].min(axis=1)
            hit |= ((ring >= self.UNISON_RING_BRIGHT)
                    & (ring - points[1].max(axis=1) >= self.UNISON_RING_OVER)
                    & (ring - points[2].max(axis=1) >= self.UNISON_RING_OVER))
        return float(hit.mean())

    def unison_ring_seen(self, index) -> bool:
        # [team] 4R: R1 过场结束后看锁暝头像外有没有白圈, 最多 UNISON_RING_WAIT 秒, 期间照常普攻(白狐期普攻本来就要打, 不算空等); 两帧达标就算有. 有界: 到点返回
        # [team] 第6版: 两个达标帧要至少相隔 UNISON_RING_GAP 秒(一条亮线划过头像只会让相邻的一两帧达标); 记下读了几帧、几帧达标、用了多久, 写进 split / no split 那一行
        start = time.time()
        hits = 0
        frames = 0
        first_hit = 0.0
        seen = False
        while time.time() - start < self.UNISON_RING_WAIT:
            self.check_combat()
            score = self.portrait_ring_score(index)
            if score is not None:
                frames += 1
                self.unison_ring_best = max(self.unison_ring_best, score)
                if score >= self.UNISON_RING_MIN:
                    hits += 1
                    if hits == 1:
                        first_hit = time.time()
                    elif time.time() - first_hit >= self.UNISON_RING_GAP:
                        seen = True
                        break
            self.click(interval=0.1)
            self.task.next_frame()
        self.unison_ring_note = f'{hits} of {frames} frames over the line in {time.time() - start:.2f}s'
        return seen

    def split_after_r1(self) -> bool:
        # [team] 4R: 本回合自己放出 R1 之后调用一次, 决定是不是现在就切给锁暝. 不拆的情况都留在场上接着按旧流程打白狐收尾(强化E → 普攻 → H2 → 二段R), 所以任何一条不满足都不会比旧流程差: ①本回合不是锁暝R送进来的(split_armed 为假); ②锁暝此刻切不上来(阵亡等, 她自己的规则返回 NO); ③要求白圈而画面上没有(见 SPLIT_NEEDS_RING)
        if self.split_checked or not self.split_armed or self.white_fox_resumed or self.finisher_start is None:
            return False
        self.split_checked = True
        suoming = self.team_char(Labels.char_suoming)
        # [team] 第6版: ④锁暝的血量读数低于她自己的低血线(Suoming.BENCH_HP_LOW)而心比她健康: 不把她送上去打 8 秒的 Suoming-2, 心留在场上打完两个形态, 然后交给莉莉回血(见 suoming_too_low)
        if suoming is not None and self.suoming_too_low(suoming):
            return False
        if suoming is None or suoming.get_switch_priority(current_char=self, has_intro=True) <= SwitchPriority.NO:
            self.logger.info('Hsin-1 no split: Suoming is not a switch target now, finish both forms in this turn')
            return False
        ring = self.unison_ring_seen(suoming.index)
        if self.SPLIT_NEEDS_RING and not ring:
            self.logger.info(f'Hsin-1 no split: no intro-ready ring on Suoming after Formshift '
                             f'(best score {self.unison_ring_best:.2f} < {self.UNISON_RING_MIN}), '
                             f'finish both forms in this turn; ring read: {self.unison_ring_note}')
            return False
        self.split_now = True
        self.logger.info(f'Hsin-1 split: Formshift done, ring on Suoming={ring} '
                         f'(best score {self.unison_ring_best:.2f}), hand over to Suoming-2; '
                         f'ring read: {self.unison_ring_note}')
        return True

    def suoming_too_low(self, suoming) -> bool:
        # [team] 第6版: 拆回合前看一眼锁暝的队伍栏血条(连续两帧). 低于她的低血线、且心自己的读数比她高时返回真, 本回合不拆. 这一条补的是 Suoming.low_hp_bench 管不到的情况: 拆回合的时刻莉莉总在梦乡的 25 秒封锁里, 锁暝找不到"能替她上场的人"就不会拒绝, 而心此刻就站在场上. 依据: 锁暝长按回路E时照样挨打(23:42:54~23:42:58 长按期间 0.79 → 0.54 → 0.41), 0.28 时一下 7271 就倒. 读不到血条、她不低、或心比她还低时什么都不做(与之前相同)
        # [team] 第6版(收尾): 这一条故意不接锁暝那个 30 秒上限(审查建议接上). 那个上限是给"拒绝被切上场"用的, 防的是选择器没人可选; 这里心本来就在场上, 不拆只是按旧流程一个回合打完, 不会卡住. 到点就恢复拆回合等于把 0.4 以下的锁暝送上去站 8 秒(run6 里她 0.28 时挨一下 7271 就倒, 阵亡即退出), 而她的血只有莉莉的回合能抬上来, 等 30 秒并不会让她更安全. 代价: 莉莉一直没把血抬上来时(莉莉阵亡、循环乱了), 每个可拆回合都不拆, 这一行日志会写出已经连续几回合、多少秒; 不想要这条就把 Suoming.BENCH_HP_LOW 设成 0(两条低血规则一起关)
        line = getattr(suoming, 'BENCH_HP_LOW', 0.0)
        hp = self.party_hp(suoming.index)
        if hp is None or hp >= line:
            if hp is not None:
                self.low_split_turns = 0
            return False
        self.task.next_frame()
        again = self.party_hp(suoming.index)
        if again is None or again >= line:
            return False
        own = self.party_hp(self.index)
        if own is not None and own <= max(hp, again):
            return False
        now = time.time()
        if self.low_split_turns == 0:
            self.low_split_since = now
        self.low_split_turns += 1
        self.logger.info(f'Hsin-1 no split: Suoming hp {max(hp, again):.2f} is below {line} '
                         f'(Hsin {"n/a" if own is None else f"{own:.2f}"}), keep the field and finish both forms '
                         f'in this turn; {self.low_split_turns} armed turn(s) in a row not split for this reason, '
                         f'{now - self.low_split_since:.0f}s since the first')
        return True

    def perform_everything(self):
        start = time.time()
        duration = 12 if self.has_intro else 6
        last_e_ready = None
        self.logger.debug(f'Hsin rotation start: duration={duration}')
        # [team] 白狐状态跨回合保留: 标记还在就直接接上收尾逻辑(提示出现时按强化E、普攻、H2、二段R; 没提示时只做有间隔的兜底E, 见 fox_plain_e_due), 18 秒预算从本次进场算起; 不再走一形态的 6/12 秒预算和 2 秒连按E
        if self.white_fox_active():
            self.finisher_start = start
            self.white_fox_resumed = True
            # [team] 第一轮兜底E: 无变奏进场立刻可按, 带变奏进场等变奏动画过去
            self.fox_plain_e_at = (start - self.FOX_PLAIN_E_INTERVAL
                                   + (self.FOX_PLAIN_E_INTRO_DELAY if self.has_intro else 0.0))
            # [team] 续接校验的期限(见 FOX_VALIDATE_TIME): 到点还没看到白狐的画面证据就清标记
            self.fox_validate_until = (start + self.FOX_VALIDATE_TIME
                                       + (self.FOX_PLAIN_E_INTRO_DELAY if self.has_intro else 0.0))
            # [team] 4R: 只有上一回合是拆出去的(split_pending), 带变奏接上收尾时才把"没证据就清标记"的期限放宽(见 FOX_VALIDATE_TIME_4R_INTRO); 没拆过的进场和 legacy 都保持第3版的 3+1.5 秒
            if self.team_4r() and self.has_intro and self.split_pending:
                self.fox_validate_until = start + self.FOX_VALIDATE_TIME_4R_INTRO
            # [team] 4R: 记下本回合是拆回合之后的那次进场(离场时指定莉莉、等莉莉只在这种回合做)
            self.split_turn = self.team_4r() and self.split_pending
            self.logger.info(f'Hsin white fox pending: resume finisher from entry, duration=18, '
                             f'age={start - self.white_fox_since:.1f}s, has_intro={self.has_intro}')
            # [team] 4R: 这是 Hsin-2(白狐收尾回合). 上一回合是拆出去的且 R1 刚放不久时, 直接认可白狐状态, 不做"到点没证据就清标记"那条校验(见 SPLIT_FOX_FRESH); "看到一形态R图标/R冷却/H1 图标就清标记"的校验照常生效. 没有白狐标记就进场(标记过期、被校验清掉、或上回合没放出 R1)时走不到这里, 本回合按一形态流程打(Hsin-1), 且因为不是锁暝R送进来的, 不会再拆
            self.turn_segment = 'Hsin-2'
            if self.split_pending and start - self.white_fox_since < self.SPLIT_FOX_FRESH:
                self.fox_validated = True
                self.logger.info('Hsin-2: white fox taken as given, Formshift was cast in the split turn')
        self.split_pending = False
        while True:
            # [team] 每 0.5 秒核对一次: 被游戏换下场就立刻收手; 标记与画面不符就退回普通逻辑; 血量过低且莉莉能接手就提前让位
            if time.time() - self.field_check_at >= self.FIELD_CHECK_INTERVAL:
                self.field_check_at = time.time()
                if self.left_field():
                    return
                # [team] 按过二段R却没等到过场确认、随后画面已是一形态: 二段R其实放出去了, 按放出收尾
                if self.lib2_slipped_out():
                    self.logger.debug('Hsin rotation end: lib2 cast')
                    return
                self.verify_white_fox()
                if self.low_hp_retreat():
                    return
            phase_start = self.finisher_start if self.finisher_start is not None else start
            phase_duration = 18 if self.finisher_start is not None else duration
            # [team] 到点即收手; 唯一的例外是一形态回合里 R1 只差几秒冷却(见 r1_wait_active). H2 之后等二段R图标的 3 秒在下面的重击分支里同步完成, 不再需要到点后的宽限
            if (self.time_elapsed_accounting_for_freeze(phase_start) >= phase_duration
                    and not self.r1_wait_active()):
                self.logger.debug(f'Hsin rotation timeout: finisher={self.finisher_start is not None}, '
                                  f'enhanced_e={self.finisher_e_sent}, h2={self.h2_completed}')
                if not self.h2_completed:
                    self.logger.debug('Hsin heavy end: duration reached')
                self.logger.debug('Hsin rotation end: duration reached')
                self.logger.info(f'Hsin rotation end: timeout, finisher={self.finisher_start is not None}, '
                                 f'enhanced_e={self.finisher_e_sent}, h2={self.h2_completed}')
                return
            self.cycle_start()
            self.logger.debug(
                f'Hsin cycle: elapsed={self.time_elapsed_accounting_for_freeze(phase_start):.2f}, '
                f'wall_elapsed={time.time() - start:.2f}, finisher={self.finisher_start is not None}, '
                f'duration={phase_duration}')
            # [team] 内置在这里有一个"H2 打过就不看图标、每轮都试通用R"的分支. 云端不走它: 二段R只在看到图标时按(紧接着的那个判断, 任何回合、H2 前后都生效). PC 原样保留这个分支(理由见 lib)
            if self.h2_completed and not self.task.is_browser():
                if self.lib(after_heavy=True):
                    self.logger.debug('Hsin rotation end: lib2 cast')
                    return
                self.logger.debug('Hsin cycle_sleep start')
                self.cycle_sleep()
                self.logger.debug('Hsin cycle_sleep end')
                continue
            if self.task.find_one(Labels.hsin_lib2, threshold=0.7):
                # [team] 二段R图标是白狐的画面证据
                self.fox_validated = True
                self.lib()
                if self.lib2_cast_this_turn:
                    self.logger.debug('Hsin rotation end: lib2 cast')
                    return
            heavy_type = self.heavy_available()
            if heavy_type == 2:
                # [team] H2 图标是白狐的画面证据
                self.fox_validated = True
                remaining = phase_duration - self.time_elapsed_accounting_for_freeze(phase_start)
                confirmed = self.handle_heavy(heavy_type)
                self.logger.debug(f'Hsin heavy end: remaining_before_hold={remaining:.2f}')
                # [team] 云端: H2 确认后最多等 H2_LIB2_WAIT 秒让二段R图标出现, 看到才按; 等不到就回到下面的普攻, 不再原地按 r. PC: 与内置相同(after_heavy=True, 1.5 秒内不看图标试通用R)
                if confirmed and self.wait_for_lib2(after_heavy=True):
                    self.logger.debug('Hsin rotation end: lib2 cast')
                    return
                self.logger.debug('Hsin cycle_sleep start')
                self.cycle_sleep()
                self.logger.debug('Hsin cycle_sleep end')
                continue
            # The live prompt controls E; a transient disappearance must not lock out retries.
            # [team] 云端 H2 打过之后(二段R还没解锁)也走这个分支: 只按提示出来的强化E和普攻, 沿用内置"H2 之后不再放普通 E/Q"的做法(PC 上 H2 打过之后在循环开头就被内置分支接走, 到不了这里)
            if self.finisher_start is not None or self.h2_completed:
                ready = self.enhanced_e_ready()
                if ready != last_e_ready:
                    self.logger.info(f'Hsin enhanced E prompt: ready={ready}, '
                                     f'previously_confirmed={self.finisher_e_sent}')
                    last_e_ready = ready
                if ready:
                    # [team] 强化E提示是白狐的画面证据
                    self.fox_validated = True
                    if self.finisher_e_sent:
                        self.logger.info('Hsin enhanced E prompt returned; retry E')
                    self.finisher_e_sent = False
                    self.cast_enhanced_e()
                # [team] 接上收尾的回合里提示没出现但E可按: 有间隔地补按一轮E(见 fox_plain_e_due), 其余时间照旧普攻
                # [team] 第6版: 拆回合后的进场里, 第一轮之后的兜底E在柱子已经在画面上时跳过(见 fox_plain_e_skip), 这一轮改走下面的普攻
                elif self.fox_plain_e_due() and not self.fox_plain_e_skip():
                    self.fox_plain_e()
                else:
                    self.logger.debug(f'Hsin enhanced E skipped: consumed={self.finisher_e_sent}')
                    self.logger.debug('Hsin normal attack start')
                    self.click()
                    self.logger.debug('Hsin normal attack end')
                self.logger.debug('Hsin cycle_sleep start')
                self.cycle_sleep()
                self.logger.debug('Hsin cycle_sleep end')
                continue
            self.logger.debug('Hsin resonance start')
            resonance_start = time.time()
            # [team] 第6版: basic 开场(见 HSIN1_OPENING)在 H1/R1 之前不按 E 和声骸, 这一轮只做下面的 R1 检查、重击和普攻; 其余情况 basic_only 为假, 与之前相同
            basic_only = self.basic_opening()
            if not basic_only and self.resonance_available():
                resonance = self.click_resonance(has_animation=False, send_click=True, time_out=0)
            else:
                resonance = (False, 0, False)
                self.logger.debug('Hsin resonance skipped: unavailable')
            self.logger.debug(f'Hsin resonance check/cast duration={time.time() - resonance_start:.3f}s')
            self.logger.debug(f'Hsin resonance end: result={resonance}')
            if resonance[0]:
                # [team] 只用于每回合那一行日志(见 log_team_turn)
                self.turn_cast.append('E')
            elif self.lib():
                if self.lib2_cast_this_turn:
                    self.logger.debug('Hsin rotation end: lib2 cast')
                    return
                # [team] 4R: 本回合放出了 R1 —— 满足条件就在这里结束回合, 由 do_perform 带同奏免费变奏切给锁暝(见 split_after_r1); 不满足就什么都不变, 接着按旧流程打白狐收尾
                if self.split_after_r1():
                    self.logger.debug('Hsin rotation end: split after R1')
                    return
            elif heavy_type:
                remaining = phase_duration - self.time_elapsed_accounting_for_freeze(phase_start)
                self.handle_heavy(heavy_type)
                self.logger.debug(f'Hsin heavy end: remaining_before_hold={remaining:.2f}')
            elif self.finisher_start is not None:
                self.logger.debug('Hsin normal attack start')
                self.click()
                self.logger.debug('Hsin normal attack end')
            else:
                self.logger.debug('Hsin echo start')
                echoed = False if basic_only else self.click_echo(time_out=0)
                self.logger.debug(f'Hsin echo end: cast={echoed}')
                # [team] 只用于每回合那一行日志(见 log_team_turn)
                if echoed:
                    self.turn_cast.append('echo')
                if not echoed:
                    self.logger.debug('Hsin normal attack start')
                    self.click()
                    self.logger.debug('Hsin normal attack end')
            self.logger.debug('Hsin cycle_sleep start')
            self.cycle_sleep()
            self.logger.debug('Hsin cycle_sleep end')

    def r1_wait_active(self) -> bool:
        # [team] 只在一形态回合到点时调用(见 R1_WAIT_MAX_CD): H1 已经打过、R 键上还有不超过 R1_WAIT_MAX_CD 秒的冷却数字、血量不低时, 把回合延长到冷却结束后 R1_WAIT_MARGIN 秒, 期间循环照常普攻并在图标可用的那一帧放 R1. 每回合只定一次截止时间, 所以最多多留 R1_WAIT_MAX_CD + R1_WAIT_MARGIN 秒; R1 放出后 finisher_start 置位, 这里恒为假
        if self.finisher_start is not None or not self.h1_done or self.R1_WAIT_MAX_CD <= 0:
            return False
        # [team] 仅云端启用
        if not self.task.is_browser():
            return False
        now = time.time()
        if self.r1_wait_until == 0.0:
            cd = self.task.get_cd('liberation')
            if not 0 < cd <= self.R1_WAIT_MAX_CD:
                return False
            hp = self.party_hp(self.index)
            if hp is not None and hp < self.PARTY_HP_LOW:
                return False
            self.r1_wait_until = now + cd + self.R1_WAIT_MARGIN
            self.logger.info(f'Hsin stays for R1: H1 done, liberation cd {cd:.1f}s, '
                             f'wait at most {cd + self.R1_WAIT_MARGIN:.1f}s more')
        return now < self.r1_wait_until

    def white_fox_active(self) -> bool:
        # [team] 标记有效 = 已置位且没过保险期; 过期就清掉, 本回合按内置的新一形态流程走
        if not self.white_fox_pending:
            return False
        if time.time() - self.white_fox_since >= self.WHITE_FOX_EXPIRE:
            self.logger.info(f'Hsin white fox pending expired after {self.WHITE_FOX_EXPIRE:.0f}s')
            self.white_fox_pending = False
            return False
        return True

    def fox_plain_e_due(self) -> bool:
        # [team] 兜底E的条件: 只在"靠标记接上收尾"的回合、本回合还没确认过强化E、H2 还没打、距上一轮够 FOX_PLAIN_E_INTERVAL 秒、E键上没有冷却数字时成立. 依据: 白狐期先是横条回路(攒满后按强化E), 再是柱状回路(攒满出 H2). 实测接续回合里, 横条→柱状那一下E(04:58:29.05)和柱状期的E(04:59:46.4)都是内置按"E键没有冷却数字"按出去的; 2fps 录像在 04:58:29 没拍到提示(一出现就被按掉), 不能证明提示模板在接续回合每次都认得出. 横条期E若在冷却, 回路攒满时冷却数字会提前消失(04:58:29.0、04:58:51.9、04:59:38.3), 这个信号不依赖提示模板. 本回合自己放 R1 的收尾(内置路径, 实测 4/4 靠提示完成)不受影响; 提示确认过强化E之后也不再补按(柱状期只靠普攻, 5.6~5.7 秒出 H2, 实测 4/4)
        return (self.white_fox_resumed and not self.finisher_e_sent and not self.h2_completed
                and time.time() - self.fox_plain_e_at >= self.FOX_PLAIN_E_INTERVAL
                and bool(self.resonance_available()))

    def fox_plain_e(self):
        # [team] 一轮兜底E: 交给内置 click_resonance, 不夹普攻, 最多按 FOX_PLAIN_E_PRESS_TIME 秒, E 进冷却就提前结束; 不沿用旧逻辑 time_out=0 那种按到"2 秒后仍可用"才停的连按
        self.fox_plain_e_at = time.time()
        # [team] 第6版: 本回合第几轮(见 fox_plain_e_skip)
        self.fox_plain_e_count += 1
        result = self.click_resonance(has_animation=False, send_click=False, time_out=self.FOX_PLAIN_E_PRESS_TIME)
        self.logger.info(f'Hsin white fox plain E without prompt: result={result}')

    def fox_plain_e_skip(self) -> bool:
        # [team] 第6版: 轮到兜底E时要不要跳过(见 FOX_PLAIN_E_PILLAR_HOLD 的注释). 全部满足才跳过: 拆回合后的进场(split_turn)且带变奏; 本回合已经按过第一轮; 进场还没超过 FOX_PLAIN_E_PILLAR_HOLD 秒; 这一帧和下一帧都读到至少 PILLAR_MIN 根柱子. 跳过后把兜底E的计时往后推一个间隔, 所以最多每 3 秒核对一次(多取一帧). 任何一条不满足都照旧按 E. 不是拆回合进场时第一行就返回, 不读画面
        if not self.split_turn or not self.has_intro or self.fox_plain_e_count < 1:
            return False
        since = time.time() - self.last_perform
        if since >= self.FOX_PLAIN_E_PILLAR_HOLD:
            if not self.fox_plain_e_resumed:
                self.fox_plain_e_resumed = True
                self.logger.info(f'Hsin-2 fallback E allowed again: no H2 {since:.1f}s after entry')
            return False
        first = self.pillar_count()
        second = None
        if first is not None and first >= self.PILLAR_MIN:
            self.task.next_frame()
            second = self.pillar_count()
        if second is None or second < self.PILLAR_MIN:
            self.logger.info(f'Hsin-2 fallback E kept: pillar read {first}/{second} of 8, {since:.1f}s after entry')
            return False
        self.fox_plain_e_at = time.time()
        self.fox_plain_e_skipped += 1
        self.logger.info(f'Hsin-2 fallback E skipped: pillars on screen ({first} and {second} of 8), '
                         f'{since:.1f}s after entry, skipped {self.fox_plain_e_skipped} this turn')
        return True

    def pillar_count(self):
        # [team] 第6版: 回路条上读得出几根金色柱子(0~8), 画面不可用返回 None. 读法和标定见 PILLAR_X0 的注释; 仅云端
        if not self.task.is_browser():
            return None
        frame = self.task.frame
        if frame is None or len(frame.shape) != 3:
            return None
        height, width = frame.shape[:2]
        if width < 640 or height < 360:
            return None
        scale_x, scale_y = width / 1920, height / 1080
        left = int(round((self.PILLAR_X0 - self.PILLAR_PITCH) * scale_x))
        right = int(round((self.PILLAR_X0 + 8 * self.PILLAR_PITCH) * scale_x))
        if left < 0 or right > width:
            return None
        gold = np.zeros(right - left, dtype=np.float64)
        rows = 0
        for top, bottom in self.PILLAR_BANDS:
            y0, y1 = int(round(top * scale_y)), int(round(bottom * scale_y))
            if y1 <= y0 or y1 > height:
                return None
            band = frame[y0:y1, left:right, :3].astype(np.int16)
            gold += ((band[..., 2] >= self.PILLAR_GOLD_RED)
                     & (band[..., 2] - band[..., 0] >= self.PILLAR_GOLD_OVER_BLUE)
                     & (band[..., 1] - band[..., 0] >= self.PILLAR_GREEN_OVER_BLUE)).sum(axis=0)
            rows += y1 - y0
        gold /= rows
        half_pillar = max(1, int(round(8 * scale_x)))
        half_gap = max(1, int(round(4 * scale_x)))
        fills = []
        for step in range(-1, 16):
            # [team] 偶数 step 是柱子中心, 奇数 step 是柱间空隙(最左、最右各多看一个空隙)
            centre = int(round((self.PILLAR_X0 + self.PILLAR_PITCH * step / 2) * scale_x)) - left
            half = half_pillar if step % 2 == 0 else half_gap
            fills.append(float(gold[max(0, centre - half):centre + half + 1].mean()))
        count = 0
        for pillar in range(8):
            fill = fills[2 * pillar + 1]
            if (fill >= self.PILLAR_FILL_MIN
                    and fill - max(fills[2 * pillar], fills[2 * pillar + 2]) >= self.PILLAR_FILL_OVER):
                count += 1
        return count

    def lib1_threshold(self) -> float:
        # [team] 仅云端收紧一形态R图标阈值(见 CLOUD_LIB1_THRESHOLD), PC 保持内置 0.7
        return self.CLOUD_LIB1_THRESHOLD if self.task.is_browser() else 0.7

    def verify_white_fox(self):
        # [team] 交叉校验: 只在"靠标记接上收尾"的回合、H2 之前做. 三种情况清标记、退回普通流程(预算仍从进场算起): ①连续两次(相隔约0.5秒)看到一形态R图标或R冷却数字(白狐期两者都不会出现); ②连续两次看到 H1 图标(H1 是一形态的重击, 实测 11 段白狐期里它的匹配分不超过 0.42, 16:11:57 误续接的回合里一直是 0.91~0.95); ③到了 fox_validate_until 还没看到任何白狐证据(强化E提示 / H2 图标 / 二段R图标, 由主循环记到 fox_validated)
        if not self.white_fox_resumed or self.h2_completed:
            return
        if not self.task.in_team()[0]:
            return
        if (self.task.find_one(Labels.hsin_lib1, threshold=self.lib1_threshold()) or self.has_cd('liberation')
                or self.heavy_available() == 1):
            self.first_form_hits += 1
        else:
            self.first_form_hits = 0
        reason = None
        if self.first_form_hits >= 2:
            reason = 'first-form R icon, R cooldown or H1 icon on screen'
        elif not self.fox_validated and time.time() >= self.fox_validate_until:
            reason = (f'no enhanced E prompt, H2 icon or 2nd-stage R icon within '
                      f'{self.fox_validate_until - self.last_perform:.1f}s of entry')
        if reason:
            self.logger.info(f'Hsin white fox pending cleared: {reason}, back to the ordinary rotation')
            self.white_fox_pending = False
            self.white_fox_resumed = False
            self.finisher_start = None
            self.finisher_e_sent = False

    def lib2_slipped_out(self) -> bool:
        # [team] 保险: 本回合对着二段R图标按过 r, cast_lib2 却没在等待时间内看到过场(云端偶尔更慢), 之后连续两次(相隔约 0.5 秒)看到一形态R图标或R冷却数字 —— 白狐期两者都不会出现, 说明二段R已经放出. 这时清白狐标记并按"本回合已放二段R"结束, 不再以收尾逻辑空打到 18 秒
        if self.lib2_pressed_at == 0.0 or self.lib2_cast_this_turn:
            return False
        if not self.task.in_team()[0]:
            return False
        if self.task.find_one(Labels.hsin_lib1, threshold=self.lib1_threshold()) or self.has_cd('liberation'):
            self.lib2_slip_hits += 1
        else:
            self.lib2_slip_hits = 0
        if self.lib2_slip_hits < 2:
            return False
        self.logger.info(f'Hsin lib2 went out without a confirmed cut-scene '
                         f'({time.time() - self.lib2_pressed_at:.1f}s after the key): first-form R on screen')
        self.lib2_cast_this_turn = True
        self.h2_guard_until = 0.0
        self.white_fox_pending = False
        self.h1_done = False
        # [team] 只用于每回合那一行日志(见 log_team_turn)
        self.turn_cast.append('R2?')
        return True

    def left_field(self) -> bool:
        # [team] 游戏自己换人(实测心剩 638 血时莉莉被换上场, 没有按切人键)后不能再按心的逻辑打. 只在队伍编号恰好缺一个(读数无歧义)且连续两帧都不是自己时才认定
        in_team, current, count = self.task.in_team()
        if not in_team or current == self.index or count != len(self.task.chars):
            return False
        self.task.next_frame()
        in_team, confirmed, count = self.task.in_team()
        if not in_team or confirmed != current or count != len(self.task.chars):
            return False
        target = None
        for char in self.task.chars:
            if char is not None and char.index == current:
                target = char
        if target is None:
            return False
        # [team] 战斗循环用 get_current_char()(第一个 is_current_char 为真的角色)决定跑谁的代码, 所以这里按内置 switch_other_char 的做法把标记交给场上的人
        for char in self.task.chars:
            if char is not None:
                char.is_current_char = (char.index == current)
        # [team] 游戏替我们切了人, 内置切人成功后做的记账在这里补上: switch_out()(离场时间、清变奏标记; 上次读到的协奏是满的话还会记增益时间并清零)、对方的上场时间、支援连切计数(主C离场时内置 _record_switch_chain 就是清零)
        self.switch_out()
        target.last_switch_in_time = time.time()
        if self.is_main_dps:
            self.task.support_chain_without_intro = 0
        self.displaced = True
        self.logger.info(f'Hsin left the field without a switch key: on field index={current} ({target}), '
                         f'white_fox_pending={self.white_fox_pending}')
        return True

    def party_hp_raw(self, index):
        # [team] 读队伍栏第 index 个角色的小血条, 返回 0~1(按满血 0.974 归一), 读不到返回 None. 判定见 PARTY_HP_* 的注释: 每一列要么是填充(白色; 低血时是最左边的一小段红色)要么是空槽, 两者合计不足 85%、填充不是从左起连续的一段、或整条全白(过场闪白)都算读不到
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

    def healer_ready(self, current_char=None, has_intro=None):
        # [team] 现在切人的话治疗(莉莉)能不能接手: 她不是场上那个人、没阵亡、不在共享的满协奏封锁里、她自己的切入规则(梦乡封锁等)也放行. 不传参数时按"心在场"判断, 变奏与否看心此刻的协奏(low_hp_retreat 用); low_hp_bench 传入场上的人和 has_intro=False
        if current_char is None:
            current_char = self
        for char in self.task.chars:
            if char is None or char is self or char is current_char or not char.is_healer:
                continue
            hp = self.party_hp(char.index)
            if hp is not None and hp <= self.PARTY_HP_DEAD:
                continue
            if char.healer_full_con_switch_locked():
                continue
            intro = bool(self.is_con_full()) if has_intro is None else has_intro
            if char.get_switch_priority(current_char=current_char, has_intro=intro) > SwitchPriority.NO:
                return char
        return None

    def low_hp_retreat(self) -> bool:
        # [team] 在场时血量低于低血线(连续两次核对, 相隔约 0.5 秒)且莉莉此刻切得上来: 提前结束本回合, 莉莉那边会返回 HIGH 接手并回血. 不打断的情况: 二段R图标已亮(先放, 过场无敌)、刚按完 H2 正在等图标、距上次提前收手不足 LOW_HP_EXIT_COOLDOWN 秒. 读不到血条或莉莉接不了手时什么都不做(与之前相同)
        if time.time() - self.low_hp_exit_at < self.LOW_HP_EXIT_COOLDOWN:
            return False
        hp = self.party_hp(self.index)
        if hp is None or hp >= self.PARTY_HP_LOW:
            self.low_hp_hits = 0
            return False
        self.low_hp_hits += 1
        if self.low_hp_hits < 2:
            return False
        if self.task.find_one(Labels.hsin_lib2, threshold=0.7):
            return False
        healer = self.healer_ready()
        if healer is None:
            return False
        self.low_hp_exit_at = time.time()
        # [team] 4R: 记下本回合是低血让位(离场时不指定莉莉以外的人, 莉莉自己会返回 HIGH)
        self.retreated = True
        self.logger.info(f'Hsin low hp {hp:.2f} on field, {healer} can take over: end the turn early, '
                         f'white_fox_pending={self.white_fox_pending}')
        return True

    def low_hp_bench(self, current_char) -> bool:
        # [team] 低血(高于"阵亡"读数、低于低血线)时要不要拒绝无变奏切入. 只在"此刻真能换到治疗"时拒绝: 场上不是莉莉, 且莉莉对场上这个人的无变奏切入返回的不是 NO(没阵亡、不在梦乡封锁和共享的满协奏封锁里, 见 healer_ready). 这样心被拒绝时选择器一定还有莉莉可选, 不会出现全员 NO. 第3版初稿只看"莉莉没阵亡", 莉莉睡着时也拒绝, 结果锁暝独自站场最多 30 秒也等不来治疗(莉莉只在自己的回合回血). 现在莉莉切不上来时照常让心进场, 进场后由 low_hp_retreat 在莉莉可用的那一刻让位. 另一个队友阵亡时不拒绝(只剩她能换). 有界: 从第一次拒绝起最多 LOW_HP_BENCH_MAX 秒, 到点放行, 且血量读回低血线以上之前不再拒绝
        if self.low_hp_bench_spent or self.teammate_down(current_char):
            return False
        if self.healer_ready(current_char, False) is None:
            return False
        now = time.time()
        if self.low_hp_bench_since == 0.0:
            self.low_hp_bench_since = now
        if now - self.low_hp_bench_since > self.LOW_HP_BENCH_MAX:
            self.low_hp_bench_spent = True
            self.logger.info(f'Hsin low hp bench ended after {self.LOW_HP_BENCH_MAX:.0f}s without a heal')
            return False
        return True

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # [team] 先看自己的队伍栏血条(仅云端读得到; 读不到时这一段什么都不做): 读成空槽(阵亡, 或正好 1 血, 画面上分不开)一律 NO, 连同奏变奏也不接 —— 16:01:25 阵亡后框架又往她身上切了 3 次, 每次白等约 10 秒; 低血(红色血条或白条不足 20%)时不接无变奏切入(见 low_hp_bench). 读到低于低血线时会多取一帧复核, 另外 low_hp_bench 会问一次莉莉的切入规则, 所以有人低血时一次选人要多花 1~3 帧
        hp = self.party_hp_checked(self.index)
        if hp is None and self.hp_down:
            # [team] 血条这一帧读不到(例如队友的大招过场刚结束), 上一次读得出时是空血: 仍按阵亡处理
            self.logger.info('Hsin party hp bar unreadable, last read was empty: not a switch target')
            return SwitchPriority.NO
        if hp is not None:
            self.hp_down = hp <= self.PARTY_HP_DEAD
            if self.hp_down:
                self.logger.info(f'Hsin party hp bar reads empty ({hp:.2f}): not a switch target')
                return SwitchPriority.NO
            if hp >= self.PARTY_HP_LOW:
                self.low_hp_bench_since = 0.0
                self.low_hp_bench_spent = False
            elif not has_intro and self.low_hp_bench(current_char):
                self.logger.info(f'Hsin low hp {hp:.2f}: no plain switch-in for now')
                return SwitchPriority.NO
        # [team] 锁暝(非DPS)大招后带着同奏免费变奏切人时固定交给心, 不让选择器把它送给已解锁的莉莉(未增益治疗优先); 这里不读 DPS 开关: DPS 模式下锁暝R后还要打回路(至少 sleep(3)), 切人时窗口已过期
        if (has_intro and current_char is not None and current_char.char_name == Labels.char_suoming
                and 0 <= time.time() - current_char.last_liberation < self.UNISON_HANDOFF_WINDOW):
            return SwitchPriority.MUST
        # [team] 4R: 锁暝放出R(Suoming-R)或打完拆回合后的回路E(Suoming-2)离场时指定心, 有没有变奏都接; 上面的阵亡/低血规则排在前面, 仍然优先. 锁暝R没放出的回合不指定, 走通用选择器(与 legacy 相同)
        if self.pinned_to_me(current_char):
            return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def enhanced_e_ready(self) -> bool:
        return bool(self.is_e_forte_full())

    def cast_enhanced_e(self) -> bool:
        self.logger.debug('Hsin enhanced E start')
        self.logger.info('Hsin enhanced E start: generic prompt ready')
        start = time.time()
        last_send = -1.0
        sends = 0
        gone_since = None
        while time.time() - start < 1.5:
            self.check_combat()
            now = time.time()
            if self.enhanced_e_ready():
                gone_since = None
                if now - last_send >= 0.25:
                    self.send_resonance_key()
                    last_send = now
                    sends += 1
                    self.logger.info(f'Hsin enhanced E key: send={sends}, elapsed={now - start:.3f}s')
            elif last_send >= 0:
                if gone_since is None:
                    gone_since = now
                elif now - gone_since >= 0.25:
                    self.finisher_e_sent = True
                    self.record_resonance_use()
                    # [team] 只用于每回合那一行日志(见 log_team_turn)
                    self.turn_cast.append('enhE')
                    self.logger.debug('Hsin enhanced E consumed; continue normal attacks')
                    self.logger.info(f'Hsin enhanced E result: confirmed=True, sends={sends}, '
                                     f'elapsed={time.time() - start:.3f}s')
                    return True
            self.task.next_frame()
        self.logger.debug('Hsin enhanced E not confirmed; retry when ready')
        self.logger.info(f'Hsin enhanced E result: confirmed=False, sends={sends}, '
                         f'elapsed={time.time() - start:.3f}s')
        return False

    def lib(self, after_heavy: bool = False) -> bool:
        self.logger.debug('Hsin liberation start')
        # [team] 看到二段R图标(hsin_lib2)就走 cast_lib2(云端、PC 都是)
        if self.task.find_one(Labels.hsin_lib2, threshold=0.7):
            return self.cast_lib2()
        # [team] 没有图标时: 云端不按(内置在 H2 确认后把通用的R图标也当二段R, 云端实测 18 轮按在形态切换键上). PC 保留内置的 after_heavy 放行(上游 #1741 特意加的"A confirmed H2 allows the generic R icon"): 上面这些依据全部来自云端录像, PC 上 hsin_lib2 模板在 H2 之后认不认得出没有验证过, 去掉放行有 PC 上二段R永远放不出的风险. 代价: 如果 PC 上 H2 之后同样会出现形态切换键, PC 仍会像内置一样按在它上面
        if after_heavy and not self.task.is_browser():
            return self.lib2_after_heavy_pc()
        # [team] 一形态图标阈值: 云端 0.8, PC 仍是内置 0.7
        has_feature = bool(self.task.find_one(Labels.hsin_lib1, threshold=self.lib1_threshold()))
        available = self.liberation_available() if has_feature else None
        self.logger.debug(f'Hsin liberation indicator: feature={has_feature}, lib2=False, available={available}')
        if not has_feature or not available:
            self.logger.debug('Hsin liberation end: feature missing or unavailable')
            return False
        liberated = bool(self.click_liberation(wait_if_cd_ready=0))
        self.logger.debug(f'Hsin liberation: lib2=False, cast={liberated}')
        if liberated:
            if self.finisher_start is None:
                # Start the finishing budget after R1 animation, accounting for subsequent freezes.
                self.finisher_start = time.time()
                self.logger.debug('Hsin finisher start: duration=18')
                self.logger.info('Hsin finisher start: R1 confirmed, duration=18')
            # [team] R1 放出: 进入白狐, 置跨回合标记(本回合没收完尾, 下次进场直接接着打); H1 标记用掉了
            self.white_fox_pending = True
            self.white_fox_since = time.time()
            self.h1_done = False
            # [team] 只用于每回合那一行日志(见 log_team_turn)
            self.turn_cast.append('R1')
        self.logger.debug(f'Hsin liberation end: cast={liberated}, lib2=False')
        return liberated

    def lib2_after_heavy_pc(self) -> bool:
        # [team] 仅 PC: 内置 lib(after_heavy=True) 在没有二段R图标时的原样做法 —— R 键可用就交给内置 click_liberation, 进了动画就算二段R放出. 比内置多做的只有清掉本队加的两个跨回合标记
        available = self.liberation_available()
        self.logger.debug(f'Hsin liberation indicator: feature=True, lib2=True, available={available}')
        if not available:
            self.logger.debug('Hsin liberation end: feature missing or unavailable')
            return False
        liberated = bool(self.click_liberation(wait_if_cd_ready=0))
        self.logger.debug(f'Hsin liberation: lib2=True, cast={liberated}')
        if liberated:
            self.lib2_cast_this_turn = True
            self.h2_guard_until = 0.0
            self.white_fox_pending = False
            self.h1_done = False
            # [team] 只用于每回合那一行日志(见 log_team_turn)
            self.turn_cast.append('R2')
        self.logger.debug(f'Hsin liberation end: cast={liberated}, lib2=True')
        return liberated

    def cast_lib2(self) -> bool:
        # [team] 放二段R, 全程有界. 前提: 这一帧看得到二段R图标且R键可用(键上有冷却数字时通用判定为不可用, 这里直接返回, 主循环继续普攻, 数字走完的那一帧再进来按, 不连发). 每次按键前都重新确认图标还在; 按过键之后队伍界面消失才算进过场, 交给内置 click_liberation 等过场结束(记冻结时间和使用时间); 过场不足 LIB2_MIN_ANIMATION 秒不算放出, 白狐标记保留. 最长: 云端 0.7*2+1.5 秒, PC 0.1*14+0.4 秒
        if not self.task.use_liberation:
            return False
        if not self.task.find_one(Labels.hsin_lib2, threshold=0.7) or not self.liberation_available():
            self.logger.debug('Hsin liberation end: lib2 icon missing or R not available')
            return False
        browser = self.task.is_browser()
        interval = self.CLOUD_LIB2_PRESS_INTERVAL if browser else self.PC_LIB2_PRESS_INTERVAL
        limit = self.CLOUD_LIB2_PRESS_LIMIT if browser else self.PC_LIB2_PRESS_LIMIT
        confirm_wait = self.CLOUD_LIB2_CONFIRM_WAIT if browser else self.PC_LIB2_CONFIRM_WAIT
        start = time.time()
        deadline = start + interval * limit + confirm_wait
        last_send = start - interval
        sends = 0
        while time.time() < deadline:
            if sends > 0 and not self.task.in_team()[0]:
                previous_liberation = self.last_liberation
                animation_start = time.time()
                self.task.in_liberation = True
                cast = bool(self.click_liberation(wait_if_cd_ready=0))
                animation = time.time() - animation_start
                if cast and animation < self.LIB2_MIN_ANIMATION:
                    cast = False
                if not cast:
                    self.last_liberation = previous_liberation
                self.logger.info(f'Hsin lib2: cast={cast}, sends={sends}, animation={animation:.2f}s')
                if cast:
                    self.lib2_cast_this_turn = True
                    self.h2_guard_until = 0.0
                    # [team] 二段R放出: 白狐收尾完成, 清掉跨回合标记; 回到一形态, H1 标记也清掉
                    self.white_fox_pending = False
                    self.h1_done = False
                    # [team] 只用于每回合那一行日志(见 log_team_turn)
                    self.turn_cast.append('R2')
                return cast
            now = time.time()
            if (sends < limit and now - last_send >= interval
                    and self.task.find_one(Labels.hsin_lib2, threshold=0.7) and self.liberation_available()):
                self.send_liberation_key()
                sends += 1
                last_send = now
                self.lib2_pressed_at = now
            elif sends == 0 or now - last_send >= confirm_wait:
                break
            self.task.next_frame()
        self.logger.info(f'Hsin lib2: no cut-scene after {sends} key press(es)')
        return False

    def heavy_available(self) -> int:
        if self.task.find_one(Labels.hsin_h2, threshold=0.7):
            return 2
        if self.task.find_one(Labels.hsin_h1, threshold=0.7):
            return 1
        return 0

    def heavy_wait_highlight_down(self, time_out: float, protect_animation: bool = False) -> bool:
        self.logger.debug(f'Hsin heavy hold start: timeout={time_out:.2f}')
        self.check_combat()
        self.task.mouse_down()
        # [team] 云端: 记录按下时刻并放宽上限; PC 上 min_hold=0, 下面的条件与内置完全等价
        hold_start = time.time()
        min_hold = 0.0
        if self.task.is_browser():
            min_hold = self.CLOUD_HEAVY_MIN_HOLD
            time_out = max(time_out, self.CLOUD_HEAVY_TIME_OUT)
        if protect_animation:
            # H2 hides the HUD; let R2 take over before retargeting interrupts the animation.
            self.h2_guard_until = time.time() + 4
            self.logger.info('Hsin H2 protection start: at most 4s through R2 transition')
        try:
            # [team] 云端要求先按够 min_hold 再认可图标消失: 误判 H2 完成会白等二段R图标 3 秒
            confirmed = bool(self.task.wait_until(
                lambda: time.time() - hold_start >= min_hold and not self.heavy_available(), time_out=time_out,
                settle_time=0.25, pre_action=self.check_combat))
        except BaseException:
            self.h2_guard_until = 0.0
            raise
        finally:
            self.task.mouse_up()
            self.logger.debug('Hsin heavy hold: mouse released')
        if not confirmed:
            self.h2_guard_until = 0.0
        self.sleep(0.01)
        self.logger.debug(f'Hsin heavy hold end: indicator_disappeared={confirmed}')
        return confirmed

    def handle_heavy(self, heavy_type: int = 0) -> bool:
        self.logger.debug('Hsin heavy check start')
        heavy_type = heavy_type or self.heavy_available()
        if not heavy_type:
            self.logger.debug('Hsin heavy end: unavailable')
            return False
        # [team] 第6版: 两行对照用的 INFO —— 可拆回合里进场到按下 H1 的秒数(开场对照); 拆回合后的进场里进场到按下 H2 的秒数(兜底E). 不是这两种回合时不读时钟
        if heavy_type == 1 and self.opening and self.h1_hold_after < 0:
            self.h1_hold_after = time.time() - self.last_perform
            self.logger.info(f'Hsin-1 opening={self.opening}: heavy hold start {self.h1_hold_after:.2f}s after entry '
                             f'(freeze-adjusted {self.time_elapsed_accounting_for_freeze(self.last_perform):.2f}s), '
                             f'cast so far {"+".join(self.turn_cast) or "none"}')
        if heavy_type == 2 and self.split_turn:
            self.logger.info(f'Hsin-2: H2 hold start {time.time() - self.last_perform:.2f}s after entry '
                             f'(freeze-adjusted {self.time_elapsed_accounting_for_freeze(self.last_perform):.2f}s), '
                             f'fallback E pressed {self.fox_plain_e_count}, skipped {self.fox_plain_e_skipped}')
        # An already-started hold gets its full window, even near the rotation deadline.
        confirmed = self.heavy_wait_highlight_down(1.2, protect_animation=heavy_type == 2)
        self.logger.debug(f'Hsin heavy: type={heavy_type}, confirmed={confirmed}')
        if confirmed and heavy_type == 2:
            self.h2_completed = True
            # [team] 记下 H2 确认时刻, 供等二段R图标使用
            self.h2_done_at = time.time()
        # [team] H1 打出: 之后 R1 只差冷却(见 R1_WAIT_MAX_CD)
        if confirmed and heavy_type == 1:
            self.h1_done = True
            # [team] 第6版: basic 开场在 H1 打出后到 R1 放出之间继续只普攻, 最多 HSIN1_BASIC_AFTER_H1 秒
            if self.opening == 'basic':
                self.basic_until = time.time() + self.HSIN1_BASIC_AFTER_H1
                # [team] 第6版(收尾): 这里重新拦住 E 和声骸, 记一行 INFO(之前 4 秒到点时可能已经记过 "E and echo allowed again", 不补这一行日志和行为对不上); 把"已放弃"清掉, 这个 3 秒到点时会再记一行 gave up
                self.basic_gave_up = False
                self.logger.info(f'Hsin-1 opening=basic: H1 out, basic attacks only (no E, no echo) until R1 or '
                                 f'{self.HSIN1_BASIC_AFTER_H1}s more')
        # [team] 只用于每回合那一行日志(见 log_team_turn)
        if confirmed:
            self.turn_cast.append(f'H{heavy_type}')
        return confirmed

    def wait_for_lib2(self, after_heavy: bool = False) -> bool:
        # [team] H2 确认后等二段R图标: 从 H2 确认起最多 H2_LIB2_WAIT 秒, 期间不普攻不按 r(与内置一样让 H2 的动画走完), 图标一出现就由 cast_lib2 按; 没等到就结束 H2 保护并返回, 由主循环回去普攻(白狐标记保留, 图标以后出现时主循环开头的判断会接着放). 云端忽略 after_heavy 参数(不让它"不看图标就按")
        self.logger.debug(f'Hsin lib2 wait start: after_heavy={after_heavy}')
        # [team] PC: 内置原样 —— H2 确认后 1.5 秒内不看图标直接试通用R(理由见 lib); 没放出来时 H2 保护也按内置留到 4 秒自己过期
        if after_heavy and not self.task.is_browser():
            confirmed = bool(self.task.wait_until(
                lambda: self.lib(after_heavy=True) and self.lib2_cast_this_turn,
                time_out=1.5, pre_action=self.check_combat))
            self.logger.debug(f'Hsin lib2 wait end: cast={confirmed}, pending={self.h2_completed and not confirmed}')
            return confirmed
        remaining = max(0.05, self.H2_LIB2_WAIT - (time.time() - self.h2_done_at))
        confirmed = bool(self.task.wait_until(
            lambda: self.cast_lib2() and self.lib2_cast_this_turn,
            time_out=remaining, pre_action=self.check_combat))
        if not confirmed:
            self.h2_guard_until = 0.0
            self.logger.info(f'Hsin lib2 icon not usable within {self.H2_LIB2_WAIT:.1f}s of H2: back to attacking, '
                             f'white_fox_pending={self.white_fox_pending}')
        self.logger.debug(f'Hsin lib2 wait end: cast={confirmed}, pending={self.h2_completed and not confirmed}')
        return confirmed
