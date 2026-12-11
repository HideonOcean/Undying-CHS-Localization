/* gbk_patch.S — D2: GBK 双字节解码裸函数（execDrawText / execTextSize 补丁块跳入）
 *
 * 由 winmm_proxy.c 的就地补丁器把两个内联循环的解码块替换为 `jmp rel32` 接驳到
 * 下面两个 helper。helper 从不 RET：正常路径用 `mov $imm,%eax; jmp *%eax` 跳回
 * 原函数续点（imm 是固定绝对地址，Engine.dll 无 ASLR），term 路径同样处理。
 *
 * 注意：禁止在此文件引入任何对符号的相对寻址假设（DLL 会被基址重定位），
 * 所有外部跳转目标都用 imm32 常量 + 寄存器间接跳转；对本 DLL 内 .data 符号
 * 的引用由链接器生成 HIGHLOW 重定位（与 winmm_slots.c 的 pfn 槽同机制）。
 */

    .text
    .balign 16

/* =====================================================================
 * _gbk_helper_draw —— 替换 execDrawText@0x103d9dd0 的解码块
 * 覆盖区间 [0x103D9ED2 .. 0x103D9F12]（65 字节，含 AND ECX,0xff）。
 *
 * 入口寄存器契约（与原文一致）：
 *   EDX = strdata（[EBP-0x44]，空串时已指向 0x10474bd8）
 *   EAX = i（[EBP-0x34]）
 *   EDI = font，EBX = 0
 *   ECX = [EBP-0x40] = lastpage（term 路径必须原样保留：0x103DA05F 用它收尾）
 * 出口：
 *   normal -> ECX = idx16（GBK 对）或 b1（单字节），EBX = [EDI+0x28] = CPP，
 *             [EBP-0x34] = i+1（GBK 对，让循环底 INC 成 i+2）/ i（单字节），
 *             跳 0x103D9F13（MOV EAX,ECX; CDQ; IDIV EBX 续）
 *   term (b1==0) -> 跳 0x103DA05F，ECX 保持 lastpage
 * 私有栈槽（循环内原文已不用）：[EBP-0x1d]=b1, [EBP-0x38]=b2 原字节
 * ===================================================================== */
    .globl _gbk_helper_draw
_gbk_helper_draw:
    incl  _g_gbk_draw_calls        /* 无条件入口计数（不看是否 GBK 对）      */
    /* ★★ 隔离实验开关：_g_gbk_d2_on == 0 时 D2 完全不解码 GBK，
       按原样把 b1 交给单字节索引路径（idx = b1），汉字就被逐字节当 ASCII
       画成方块 —— 用来判定「日记汉字到底走不走 D2」这条链路。 */
    cmpl  $0, _g_gbk_d2_on
    jne   .Ld2_on
    mov   (%edx,%eax), %al         /* b1 = str[i] */
    mov   %al, -0x1d(%ebp)         /* 单字节路径从这里取 b1 */
    jmp   2f
.Ld2_on:
    mov   (%edx,%eax), %al         /* b1 = str[i]                      8A 04 02 */
    test  %al, %al                 /*                                 84 C0    */
    jz    1f                       /* term -> 0x103DA05F                        */
    cmp   $0x80, %al               /* 高位字节观测：首次见到 >=0x80 的字节时  */
    jb    7f                       /* 抓取 str/i/font 与前后 12 字节           */
    incl  _g_gbk_draw_high
    /* ★ 逐次记录开关（2026-11-03 探针）：probe_on 非 0 时**每次** RCT 高位
       都刷新 str/font/i/b0b1b2 并 +probe_cnt（C 侧线程抽样打印当前串长度/前缀）；
       为 0 则沿用旧"首次抓取"行为。不改寄存器契约（原块本就复写这些）。
       注：EDX=strdata、EAX 已非 i（AL 覆写）、ECX 未动=lastpage，全部沿用原文。 */
    cmpl  $0, _g_gbk_probe_on
    jz    .Lprobe_gate_first
    incl  _g_gbk_probe_cnt
    jmp   .Lprobe_capture
.Lprobe_gate_first:
    cmpl  $0, _g_gbk_draw_seen
    jne   7f
    movl  $1, _g_gbk_draw_seen
.Lprobe_capture:
    mov   %edx, _g_gbk_draw_str
    mov   %edi, _g_gbk_draw_font
    /* 注意：AL 已被字节覆写，EAX 不再等于 i —— 索引一律取 [EBP-0x34] */
    mov   -0x34(%ebp), %ecx
    mov   %ecx, _g_gbk_draw_i
    add   %ecx, %edx               /* edx = str + i                          */
    mov   (%edx), %ecx
    mov   %ecx, _g_gbk_draw_b0
    mov   4(%edx), %ecx
    mov   %ecx, _g_gbk_draw_b1
    mov   8(%edx), %ecx
    mov   %ecx, _g_gbk_draw_b2
    sub   -0x34(%ebp), %edx        /* 恢复 edx = strdata                     */
7:
    mov   %al, -0x1d(%ebp)         /* save b1                                */
    cmp   $0x81, %al               /* b1 < 0x81 -> 单字节                     */
    jb    2f
    cmp   $0xFE, %al               /* b1 > 0xFE -> 单字节                     */
    ja    2f
    mov   -0x34(%ebp), %eax        /* EAX 的低字节已被 b1 覆写，重取 i        */
    movzbl 0x1(%edx,%eax), %edx    /* b2 = str[i+1]（edx=strdata, eax=i）     */
    mov   %dl, -0x38(%ebp)         /* save raw b2                            */
    cmp   $0x40, %dl
    jb    2f                       /* b2 < 0x40 -> 非尾随，按单字节            */
    cmp   $0x7E, %dl
    jbe   3f                       /* 0x40..0x7E -> off = b2-0x40              */
    cmp   $0x80, %dl
    jb    2f                       /* 0x7F 空隙 -> 单字节                     */
    cmp   $0xFE, %dl
    ja    2f                       /* b2 > 0xFE -> 单字节                     */
    sub   $0x80, %edx
    add   $0x3F, %edx              /* off = b2-0x80+0x3F                      */
    jmp   4f
3:
    sub   $0x40, %edx
4:
    movzbl -0x1d(%ebp), %ecx       /* ecx = b1                               */
    sub   $0x81, %ecx              /* lead_off = b1-0x81                      */
    imul  $0xC0, %ecx, %ecx        /* *192                                   */
    lea   0x101(%ecx,%edx), %ecx   /* idx16 = 0x101 + lead_off*0xC0 + off     */
    incl  _g_gbk_draw_n            /* 非锁存计数：画侧是否走到本 helper       */
    cmpl  $0, _g_gbk_flag
    jne   5f
    movl  $1, _g_gbk_flag
    mov   %edi, _g_gbk_font          /* 保存运行时字体指针（DRAW）          */
    movl  $1, _g_gbk_src             /* 1 = execDrawText helper            */
    movzbl -0x1d(%ebp), %eax
    mov   %eax, _g_gbk_lead
    movzbl -0x38(%ebp), %eax
    mov   %eax, _g_gbk_trail
    mov   %ecx, _g_gbk_idx16
5:
    mov   -0x34(%ebp), %eax        /* i                                      */
    inc   %eax
    mov   %eax, -0x34(%ebp)        /* [EBP-0x34] = i+1 -> 循环底 INC 成 i+2   */
    jmp   6f
2:
    movzbl -0x1d(%ebp), %ecx       /* 单字节: idx = b1                       */
6:
    mov   0x28(%edi), %ebx         /* EBX = CPP                              */
    mov   $0x103d9f13, %eax        /* 续: MOV EAX,ECX; CDQ; IDIV EBX         */
    jmp   *%eax
1:
    mov   $0x103da05f, %eax        /* term 路径, ECX 仍 = lastpage           */
    jmp   *%eax

    .balign 16

/* =====================================================================
 * _gbk_helper_size —— 替换 execTextSize@0x103dac00 的解码块
 * 覆盖区间 [0x103DAD25 .. 0x103DAD60]（60 字节，含 AND ECX,0xff）。
 *
 * 入口寄存器契约：
 *   EAX = strdata（[EBP-0x50]，空串回退 0x10474bd8 已在循环顶处理）
 *   ECX = i，EDI = font，EBX = 0（循环底 XOR EBX,EBX）
 * 出口：
 *   normal -> ECX = idx16 或 b1，ESI = [EDI+0x28] = CPP，
 *             [EBP-0x20] = i+1（GBK 对，循环底 INC 成 i+2）/ i（单字节），
 *             [EBP-0x3c] = 0（复刻原 MOV [EBP-0x3c],EBX），跳 0x103DAD61
 * 私有栈槽：[EBP-0x11]=b1, [EBP-0x18]=b2 原字节
 * ===================================================================== */
    .globl _gbk_helper_size
_gbk_helper_size:
    /* D3: 记录一个"已烘 CJK 的字体"指针给 Canvas 侧替换用（只认页数 > 4 的）
       ★ 槽里已有值时**也要复查其有效性**：此前用 StaticLoadObject 主动加载的
         对象可能已被 GC 回收，内存被复用成字符串。若旧值 NumPages 越界，就用
         当前这个真实、引擎正在使用的字体覆盖它。 */
    cmpl  $4, 0x30(%edi)
    jbe  1f                        /* 当前字体页数不足，不是 CJK 字体 */
    /* ★ 必须保住 EAX（= strdata，下一条 mov (%eax,%ecx),%dl 要用）。 */
    push  %eax
    mov   _g_gbk_cjk_font, %eax    /* 复用 EAX 查旧值（已压栈保护） */
    test  %eax, %eax
    jz    2f                       /* 槽空 -> 直接记录 */
    mov   0x30(%eax), %eax         /* 旧值 NumPages */
    cmp   $5, %eax
    jb    2f                       /* 旧值已失效 -> 覆盖 */
    cmp   $4096, %eax
    ja    2f                       /* 旧值已失效 -> 覆盖 */
    pop   %eax                     /* 旧值有效 -> 保留原字体槽 */
    jmp   1f
2:
    mov   %edi, _g_gbk_cjk_font
    pop   %eax                     /* 恢复 strdata */
1:
    mov   (%eax,%ecx), %dl         /* b1 = str[i]                      8A 14 08 */
    movl  $0, -0x3c(%ebp)          /* [EBP-0x3c]=0（宽累加器初始化）             */
    mov   %dl, -0x11(%ebp)         /* save b1                                  */
    cmp   $0x81, %dl
    jb    1f
    cmp   $0xFE, %dl
    ja    1f
    movzbl 0x1(%eax,%ecx), %edx    /* b2 = str[i+1]（eax=strdata, ecx=i）       */
    mov   %dl, -0x18(%ebp)         /* save raw b2                              */
    cmp   $0x40, %dl
    jb    1f
    cmp   $0x7E, %dl
    jbe   2f
    cmp   $0x80, %dl
    jb    1f
    cmp   $0xFE, %dl
    ja    1f
    sub   $0x80, %edx
    add   $0x3F, %edx
    jmp   3f
2:
    sub   $0x40, %edx
3:
    movzbl -0x11(%ebp), %ecx       /* ecx = b1                                 */
    sub   $0x81, %ecx
    imul  $0xC0, %ecx, %ecx
    lea   0x101(%ecx,%edx), %ecx   /* idx16                                   */
    incl  _g_gbk_size_n            /* 非锁存计数：量侧 helper 调用次数          */
    cmpl  $0, _g_gbk_flag
    jne   4f
    movl  $1, _g_gbk_flag
    mov   %edi, _g_gbk_font          /* 保存运行时字体指针（SIZE）          */
    movl  $2, _g_gbk_src             /* 2 = execTextSize helper            */
    movzbl -0x11(%ebp), %eax
    mov   %eax, _g_gbk_lead
    movzbl -0x18(%ebp), %eax
    mov   %eax, _g_gbk_trail
    mov   %ecx, _g_gbk_idx16
4:
    mov   -0x20(%ebp), %eax        /* i                                       */
    inc   %eax
    mov   %eax, -0x20(%ebp)        /* [EBP-0x20]=i+1 -> 循环底 INC 成 i+2      */
    jmp   5f
1:
    movzbl -0x11(%ebp), %ecx       /* 单字节: idx = b1                        */
5:
    mov   0x28(%edi), %esi         /* ESI = CPP                               */
    mov   $0x103dad61, %eax        /* 续: MOV EAX,ECX; CDQ; IDIV ESI          */
    jmp   *%eax

    .balign 16

/* =====================================================================
 * D3 helper A —— UCanvas::WrappedPrint 量宽循环的解码块
 * 覆盖 [0x10364464 .. 0x10364477]（20 B），续点 0x10364478。
 *
 * 入口（与原文一致，此时 charmap 分支已跑完）：
 *   EBX = i，[EBP+0x20] = strdata，[EBP+0x18] = font(UFont*)
 *   [EBP-0x7c] = 映射后的单字节字符（仅在非 GBK 对时使用）
 * 出口：
 *   跳 0x10364478（MOV EDX,[EBP+0x18]; IMUL ESI,EAX; SUB ECX,ESI）
 *   ⇒ ECX = idx，ESI = 字体 CPP，EAX = idx / CPP = 页号
 *   GBK 对时 EBX = i+1（循环底的 INC EBX 使其变成 i+2）
 * ===================================================================== */
    .globl _gbk_helper_measure
_gbk_helper_measure:
    mov   0x20(%ebp), %eax          /* strdata */
    movzbl (%eax,%ebx), %ecx        /* b1 */
    cmp   $0x81, %ecx
    jb    2f
    cmp   $0xfe, %ecx
    ja    2f
    movzbl 1(%eax,%ebx), %edx       /* b2 */
    cmp   $0x40, %edx
    jb    2f
    cmp   $0x7e, %edx
    jbe   3f
    cmp   $0x80, %edx
    jb    2f
    cmp   $0xfe, %edx
    ja    2f
    sub   $0x80, %edx
    add   $0x3f, %edx
    jmp   4f
3:
    sub   $0x40, %edx
4:
    sub   $0x81, %ecx
    imul  $0xc0, %ecx, %ecx
    lea   0x101(%ecx,%edx), %ecx    /* idx16 */
    incl  _g_gbk_canvas_pairs
    /* 字体替换：CJK 字体已知则整段改用（写回 [EBP+0x18]，续点会再读它） */
    mov   _g_gbk_cjk_font, %edx
    test  %edx, %edx
    jz    6f
    cmpl  $4, 0x30(%edx)
    jbe   6f
    mov   %edx, 0x18(%ebp)
    jmp   5f
6:
    mov   0x18(%ebp), %edx
5:
    inc   %ebx                      /* 双字节：前进 2（循环底还有 INC EBX） */
    jmp   7f
2:
    movzbl -0x7c(%ebp), %ecx        /* 单字节：用 charmap 映射值 */
    mov   0x18(%ebp), %edx
7:
    mov   0x28(%edx), %esi          /* CPP */
    mov   %ecx, %eax
    cltd
    idivl %esi
    incl  _g_gbk_canvas_measure_n
    /* EAX 必须保留 page（续点 0x10364478: IMUL ESI,EAX）——跳转走 EDX
       （续点第一句 MOV EDX,[EBP+0x18] 立刻重载 EDX） */
    mov   $0x10364478, %edx
    jmp   *%edx

    .balign 16

/* =====================================================================
 * D3 helper B —— UCanvas::WrappedPrint 绘制循环的解码块
 * 覆盖 [0x10364720 .. 0x10364733]（20 B），续点 0x10364734。
 *
 * 入口：EBX = 0，[EBP-0x38] = i，[EBP-0x8c] = strdata（[EBP+0xffffff74]），
 *       [EBP+0x18] = font，[EBP-0x74] = 映射后的单字节字符
 * 出口：跳 0x10364734（CMP EAX,[EDI+0x30]）
 *   ⇒ EDI = 字体，ESI = CPP，EAX = 页号，ECX = idx
 *   GBK 对时 [EBP-0x38] = i+1（循环底 INC 得 i+2）
 * ===================================================================== */
    .globl _gbk_helper_cdraw
_gbk_helper_cdraw:
    incl  _g_gbk_canvas_draw_calls
    mov   -0x38(%ebp), %eax         /* i */
    mov   -0x8c(%ebp), %edx         /* strdata（[EBP+0xffffff74]） */
    movzbl (%edx,%eax), %ecx        /* b1 */
    cmp   $0x81, %ecx
    jb    2f
    cmp   $0xfe, %ecx
    ja    2f
    movzbl 1(%edx,%eax), %esi       /* b2 */
    cmp   $0x40, %esi
    jb    2f
    cmp   $0x7e, %esi
    jbe   3f
    cmp   $0x80, %esi
    jb    2f
    cmp   $0xfe, %esi
    ja    2f
    sub   $0x80, %esi
    add   $0x3f, %esi
    jmp   4f
3:
    sub   $0x40, %esi
4:
    sub   $0x81, %ecx
    imul  $0xc0, %ecx, %ecx
    lea   0x101(%ecx,%esi), %ecx    /* idx16 */
    lea   1(%eax), %edx
    mov   %edx, -0x38(%ebp)         /* i+1 */
    incl  _g_gbk_canvas_pairs
    /* 抓一次原始 Canvas 字体指针，便于日志判定（不参与替换） */
    cmpl  $0, _g_gbk_canvas_font
    jne   8f
    mov   0x18(%ebp), %eax
    mov   %eax, _g_gbk_canvas_font
8:
    mov   0x18(%ebp), %edi          /* font */
    mov   _g_gbk_cjk_font, %eax
    test  %eax, %eax
    jz    5f
    cmpl  $4, 0x30(%eax)
    jbe   5f
    mov   %eax, %edi
5:
    mov   0x28(%edi), %esi          /* CPP */
    mov   %ecx, %eax
    cltd
    idivl %esi
    incl  _g_gbk_canvas_draw_n
    /* EAX 必须保留 page（续点 0x10364734: CMP EAX,[EDI+0x30]）——跳转走 EBX
       （续点在 0x1036477A 才 LEA EBX,... 设置它，之前不读 EBX） */
    mov   $0x10364734, %ebx
    jmp   *%ebx
2:
    movzbl -0x74(%ebp), %ecx        /* 单字节：charmap 映射值 */
    mov   0x18(%ebp), %edi
    jmp   5b                        /* 回到统一出口（EDI 已就位） */

    .balign 16

/* =====================================================================
 * D3 helper C —— UCanvas::execTextSize 的内联循环解码块
 * 覆盖 [0x103666A0 .. 0x103666B0]（17 B），续点 0x103666B1。
 *
 * 入口：ECX = i，EDI = font，EBX = 0，[EBP-0x18] = 映射后的单字节字符，
 *       [EBP-0x50]/[EBP-0x4c] = FString data/len，[EBP-0x1c] = 字符计数
 * 出口：跳 0x103666B1（MOV EDX,[EDI+0x30]; IMUL ESI,EAX; SUB ECX,ESI）
 *   ⇒ EDI = 字体，ESI = CPP，EAX = 页号，ECX = idx
 *   GBK 对时 [EBP-0x1c] = i+1（循环底 INC 得 i+2）
 * ===================================================================== */
    .globl _gbk_helper_ctsize
_gbk_helper_ctsize:
    mov   -0x50(%ebp), %eax         /* strdata */
    cmpl  $0, -0x4c(%ebp)           /* 空 FString 用引擎静态空串 */
    jne   1f
    mov   $0x10474bd8, %eax
1:
    movzbl (%eax,%ecx), %edx        /* b1（ECX = i） */
    cmp   $0x81, %edx
    jb    2f
    cmp   $0xfe, %edx
    ja    2f
    movzbl 1(%eax,%ecx), %esi       /* b2 */
    cmp   $0x40, %esi
    jb    2f
    cmp   $0x7e, %esi
    jbe   3f
    cmp   $0x80, %esi
    jb    2f
    cmp   $0xfe, %esi
    ja    2f
    sub   $0x80, %esi
    add   $0x3f, %esi
    jmp   4f
3:
    sub   $0x40, %esi
4:
    mov   %ecx, %eax
    inc   %eax
    mov   %eax, -0x1c(%ebp)         /* 字符计数 = i+1 -> 循环底得 i+2 */
    mov   %edx, %ecx
    sub   $0x81, %ecx
    imul  $0xc0, %ecx, %ecx
    lea   0x101(%ecx,%esi), %ecx    /* idx16 */
    incl  _g_gbk_canvas_pairs
    mov   _g_gbk_cjk_font, %eax
    test  %eax, %eax
    jz    5f
    cmpl  $4, 0x30(%eax)
    jbe   5f
    mov   %eax, %edi
    jmp   5f
2:
    movzbl -0x18(%ebp), %ecx        /* 单字节：charmap 映射值 */
5:
    mov   0x28(%edi), %esi          /* CPP */
    mov   %ecx, %eax
    cltd
    idivl %esi
    incl  _g_gbk_canvas_size_n
    /* EAX 必须保留 page（续点 0x103666B1: IMUL ESI,EAX）——跳转走 EDX
       （续点第一句 MOV EDX,[EDI+0x30] 立刻重载 EDX） */
    mov   $0x103666b1, %edx
    jmp   *%edx

/* =====================================================================
 * D3b helper —— UCanvasNew::WrappedPrintNew 的取字/映射节点
 * 覆盖 EngineRenewal.dll RVA 0x1FF41 起 6 字节：`FF B5 3C FD FF FF`
 *                                   = push -0x2c4(%ebp)
 *
 * 为什么是 0x1FF41 而不是 0x1FF0B：0x1FF0B 的 `mov (%edi),%al` 只在**整串第一个字**
 * 走一次；循环回边在 0x20441，`jne 0x1001FF41`，即后续每个字都从 0x1FF41 起。
 * 而 0x1FF41 正好在 4 个 RemapChar 分支（主循环/下划线/&）**之前**，一处拦截全覆盖。
 *
 * 入口契约（两条路径一致，已逐条核对）：
 *   AL  = 当前字符 b1（0x1FF0B 或 0x20437 的 `mov (%edi),%al` 写入）
 *   EDI = &str[i]（指向当前字符）
 *   ESI = font（UFont*，来自 0x1FF25 / 0x20424 的 `mov -0x294(%ebp),%esi`）
 *   EBX = 栈帧基址（不可破坏）
 * 出口：
 *   GBK 对 -> idx16 写 [EBP-0x290]、EAX=idx16、[EBP-0x2c0]=0（清 & 转义标志）、
 *             [EBP-0x2b0]=EDI+1（循环尾 INC 后成 i+2）、
 *             可替换 ESI 与 [EBP-0x294]（两者必须同改：0x1FFD0 与 0x20424 都读 -0x294）
 *             跳续点 0x1FFB5（mov 0x28(%esi),%edi; cltd; idiv %edi）
 *   单字节 -> 复刻被覆盖的 `push -0x2c4(%ebp)`，跳 0x1FF47（mov %esi,%ecx; ...; call RemapChar）
 *
 * ★ 绝对地址纪律：EngineRenewal.dll 带 DYNAMIC_BASE（可重定位），**禁止**用
 *   `mov $0x1001xxxx,%eax` 这类 VA 常量。续点地址由 C 侧在打补丁时按实际基址
 *   算好存进 _g_gbk_ren_j_* 两个槽，这里只做 `jmp *mem`。
 * ===================================================================== */
    .globl _gbk_helper_wrpnew
_gbk_helper_wrpnew:
    incl  _g_gbk_ren_calls
    cmp   $0x81, %al               /* b1 < 0x81 -> 单字节 */
    jb    .Lwrp_single
    cmp   $0xFE, %al               /* b1 > 0xFE -> 单字节 */
    ja    .Lwrp_single
    movzbl 1(%edi), %edx           /* b2 */
    cmp   $0x40, %dl
    jb    .Lwrp_single
    cmp   $0x7E, %dl
    jbe   .Lwrp_off_lo             /* 0x40..0x7E -> off = b2-0x40 */
    cmp   $0x80, %dl
    jb    .Lwrp_single             /* 0x7F 空隙 -> 单字节 */
    cmp   $0xFE, %dl
    ja    .Lwrp_single
    sub   $0x80, %edx
    add   $0x3F, %edx              /* off = b2-0x80+0x3F */
    jmp   .Lwrp_have_off
.Lwrp_off_lo:
    sub   $0x40, %edx
.Lwrp_have_off:
    movzbl %al, %ecx               /* ecx = b1 */
    sub   $0x81, %ecx              /* lead_off = b1-0x81 */
    imul  $0xC0, %ecx, %ecx        /* *192 */
    lea   0x101(%ecx,%edx), %ecx   /* idx16 = 0x101 + lead_off*0xC0 + off */
    incl  _g_gbk_ren_pairs
    /* ---- 探针：字符串字节长度直方图（区分日记 vs 字幕的最后候选）----
       已排除：返回地址、FPlane、(v18,v1c,flags,canvas)、入参字体 —— 日记与
       字幕在 D3b 层全部相同（[D3bI] 单桶）。
       剩下的可见差异只有串长：日记是整段长文，字幕是短句。
       同一串会被逐字调用，故用「上次统计过的串指针」去重，只统计一次。
       只扫前 511 字节，够区分量级即可。 */
    /* ★ 只在**串首字符**处统计（EDI == 0x14(%ebx)），保证每串恰好一次。
       之前用「上次串指针」去重，串被交替调用时会重复计数（失真）。 */
    cmp   0x14(%ebx), %edi
    jne   .Llen_done
    push  %eax
    push  %ecx
    push  %edx
    push  %esi
    mov   0x14(%ebx), %esi         /* esi = 串起点 */
    xor   %ecx, %ecx               /* 长度 */
.Llen_loop:
    cmpb  $0, (%esi)
    je    .Llen_calc
    inc   %esi
    inc   %ecx
    cmp   $511, %ecx
    jb    .Llen_loop
.Llen_calc:
    /* 分成 4 档：0..15 / 16..63 / 64..255 / 256+ */
    xor   %eax, %eax
    cmp   $16, %ecx
    jb    .Llen_b0
    mov   $1, %eax
    cmp   $64, %ecx
    jb    .Llen_b0
    mov   $2, %eax
    cmp   $256, %ecx
    jb    .Llen_b0
    mov   $3, %eax
.Llen_b0:
    incl  _g_gbk_len_cnt(,%eax,4)
    pop   %esi
    pop   %edx
    pop   %ecx
    pop   %eax
.Llen_done:
    /* ---- 探针：绘制起始 Y（Canvas.CurY，最后一个未测的判别依据）----
       已排除：返回地址 / FPlane / (v18,v1c,flags,canvas) / 入参字体 / 串长。
       调用点 0x10020A90 反汇编实锤：
         cvttss2si 0x48(%ecx),%esi   ; esi = Y = Canvas->CurY（含换行推进）
         cvttss2si 0x44(%ecx),%edx   ; edx = X = Canvas->CurX
       并把 esi 作为**第一个参数**压栈 -> 函数内是 0x18(%ebx)。
       字幕固定在画面底部、日记在书页中部，Y 量级必然不同。
       记录 4 槽：(Y 的 32 位原值, 计数)。 */
    mov   0x18(%ebx), %edx
    mov   $_g_gbk_y_h, %eax
    push  %ecx
    mov   $4, %ecx
.Lyh_scan:
    cmpl  $0, (%eax)
    je    .Lyh_empty
    cmp   (%eax), %edx
    je    .Lyh_hit
    add   $8, %eax
    dec   %ecx
    jnz   .Lyh_scan
    jmp   .Lyh_done
.Lyh_empty:
    mov   %edx, (%eax)
    movl  $0, 4(%eax)
.Lyh_hit:
    incl  4(%eax)
.Lyh_done:
    pop   %ecx
    /* ---- 探针：绘制目标尺寸（ClipX/ClipY）----
       日记画进书页 ScriptedTexture（小画布），字幕画到全屏（大画布）。
       之前的 canvas 指针探针只比了指针本身（同一对象），没比它的尺寸。
       取 canvas(-0x298(%ebp)) 的 +0x30 / +0x34 两个 dword 作为一对。
       只读；非法指针直接跳过（< 0x10000 视为空）。 */
    push  %eax
    push  %edx
    push  %ecx
    push  %esi
    mov   -0x298(%ebp), %esi
    test  %esi, %esi
    jz    .Lclip_done
    cmp   $0x10000, %esi
    jb    .Lclip_done
    /* ★ 引擎 0x1002005C 实锤：canvas+0x7c 才是**渲染目标对象**
       （随后 push 0xac/0xa8/0x5c 三个它的字段）。日记画进书页纹理、
       字幕画到屏幕，这个指针必然是两个不同的值。
       仅当目标尺寸合理时才计入（防野指针）。 */
    mov   0x7c(%esi), %eax         /* canvas->RenderTarget */
    test  %eax, %eax
    jz    .Lclip_done
    cmp   $0x10000, %eax
    jb    .Lclip_done
    mov   0xa8(%eax), %edx         /* 目标宽 */
    cmp   $8192, %edx
    ja    .Lclip_done
    mov   $_g_gbk_clip_h, %esi
    mov   $4, %ecx
.Lclip_scan:
    cmpl  $0, (%esi)
    je    .Lclip_empty
    cmp   (%esi), %eax
    je    .Lclip_hit
    add   $8, %esi
    dec   %ecx
    jnz   .Lclip_scan
    jmp   .Lclip_done
.Lclip_empty:
    mov   %eax, (%esi)
    movl  $0, 4(%esi)
.Lclip_hit:
    incl  4(%esi)
.Lclip_done:
    pop   %esi
    pop   %ecx
    pop   %edx
    pop   %eax
    /* ---- 探针：D3b 实际读到的页号直方图（决定性） ----
       页号 = idx16 / CPP（CPP=256）。记录 <36 / 36..66 / 67..97 / >=98 四档。
       日记若走 D3b 且吃了偏移，会落在 67..97；若没走偏移，落 36..66。 */
    mov   %ecx, %eax
    shr   $8, %eax                 /* page = idx16 >> 8（CPP=256） */
    push  %edx
    xor   %edx, %edx
    cmp   $36, %eax
    jb    .Lpg_b0
    mov   $1, %edx
    cmp   $67, %eax
    jb    .Lpg_b0
    mov   $2, %edx
    cmp   $98, %eax
    jb    .Lpg_b0
    mov   $3, %edx
.Lpg_b0:
    incl  _g_gbk_ren_pg(,%edx,4)
    pop   %edx
    /* ---- 探针：原始字体指针直方图（4 槽 × 16B），用于区分日记 vs 字幕 ----
       槽布局: [+0]=原始字体指针 [+4]=计数 [+8]=EBX+0x20 [+12]=EBX+0x24
       "原始"= 替换**之前**的 [EBP-0x294]（每句首字为真实调用者字体）。
       只用 EAX/EDX；ECX 压栈保护（idx16）；ESI/EDI/EBX 不动。 */
    push  %ecx
    mov   -0x294(%ebp), %edx       /* 候选字体指针 */
    mov   $_g_gbk_ren_fp, %eax     /* 表基址 */
    mov   $4, %ecx
.Lfp_scan:
    cmpl  $0, (%eax)
    je    .Lfp_empty
    cmp   (%eax), %edx
    je    .Lfp_hit
    add   $16, %eax
    dec   %ecx
    jnz   .Lfp_scan
    jmp   .Lfp_done                /* 表满且无匹配：丢弃 */
.Lfp_empty:
    mov   %edx, (%eax)
    movl  $0, 4(%eax)
.Lfp_hit:
    incl  4(%eax)
    cmpl  $0, 8(%eax)              /* 首次命中时记录缩放 */
    jne   .Lfp_done
    mov   0x20(%ebx), %edx
    mov   %edx, 8(%eax)
    mov   0x24(%ebx), %edx
    mov   %edx, 12(%eax)
.Lfp_done:
    pop   %ecx
    /* 字体替换：CJK 字体已知且确实多页时，ESI 与 [EBP-0x294] 同改。
       ★ 隔离实验：_g_gbk_ren_swap_on == 0 时完全关闭替换。 */
    cmpl  $0, _g_gbk_ren_swap_on
    je    .Lwrp_pair_go
    mov   _g_gbk_cjk_font, %edx
    test  %edx, %edx
    jz    .Lwrp_pair_go
    /* ---- 字体有效性校验（学 SR_GAME_CHINESE 的状态机思路）----
       目的：任何一项不合法就**不换字体**，走原路径。
       宁可中文不显示，也绝不把无效对象交给引擎（那会 GPF）。
       校验项：
       ① NumPages 在 [5, 4096]（UFont 页数组的合理范围）
       ② Pages 数组指针非空
       ③ 目标页 = idx16/CPP，必须 < NumPages
       ④ 目标页的纹理对象指针非空
       全部通过才替换；任一失败 -> 记一次拒绝，continue 原路径。 */
    mov   0x30(%edx), %eax         /* NumPages */
    cmp   $5, %eax
    jb    .Lrej1_badptr            /* < 5：指针已失效（GC 回收/内存复用） */
    cmp   $4096, %eax
    ja    .Lrej1_badptr            /* 异常大：同上 */
    mov   0x2c(%edx), %esi         /* Pages 数组 */
    test  %esi, %esi
    jz    .Lrej2                   /* ② Pages 空指针 */
    /* ③④ 计算 page/chr 并校验页记录
       ★ 绝不能碰 %ebp（帧基址）。
       ★★ ECX 里是 idx16，绝不能丢 —— 后续 -0x290 落槽与续点 idiv 都靠它。
          而 div 要用 ECX 作除数，所以把 idx16 先存进 -0x2cc 栈槽，
          校验完再取回。 */
    mov   %ecx, -0x8(%ebp)       /* 保存 idx16 */
    mov   %ecx, %eax               /* 被除数 */
    push  %edx                     /* 保存 font（EDX 要被 div 占用） */
    mov   0x28(%edx), %ecx         /* CPP（临时占用 ECX） */
    test  %ecx, %ecx
    jz    .Lwrp_chk_pop
    xor   %edx, %edx
    divl  %ecx                     /* EAX=page, EDX=chr */
    pop   %ecx                     /* ECX = font */
    cmp   0x30(%ecx), %eax         /* page < NumPages ? */
    jae   .Lrej3
    shl   $4, %eax
    add   %esi, %eax               /* &Page（ESI = Pages 数组） */
    cmp   8(%eax), %edx            /* chr < NumCharacters ? */
    jae   .Lrej4
    mov   4(%eax), %eax            /* Page.Data = &FFontCharacter[0] */
    test  %eax, %eax
    jz    .Lrej5
    shl   $4, %edx
    add   %edx, %eax               /* &FFontCharacter[chr] */
    mov   (%eax), %eax             /* +0 = UTexture* */
    test  %eax, %eax
    jz    .Lrej6
    mov   -0x8(%ebp), %ecx       /* ★ 恢复 idx16 */
    jmp   .Lwrp_swap_ok
.Lwrp_chk_pop:
    pop   %ecx                     /* 弹出 font，恢复栈平衡 */
    mov   -0x8(%ebp), %ecx       /* ★ 恢复 idx16 */
.Lrej1_badptr:
    incl  _g_gbk_rej1
    /* ★ 指针失效自救：把 font 槽清零，让 C 侧兜底线程重新加载。
       用 flag 防抖，避免每帧重复触发。 */
    cmpl  $0, _g_gbk_need_reload
    jne   .Lrej1_go
    movl  $1, _g_gbk_need_reload
    movl  $0, _g_gbk_cjk_font
    /* 首次失效时快照实读值，供日志判定 */
    cmpl  $0, _g_gbk_diag_done
    jne   .Lrej1_go
    movl  $1, _g_gbk_diag_done
    mov   %edx, _g_gbk_diag1        /* font 指针 */
    mov   0x30(%edx), %eax
    mov   %eax, _g_gbk_diag2        /* NumPages 实读值 */
    mov   0x28(%edx), %eax
    mov   %eax, _g_gbk_diag3        /* CPP 实读值 */
    mov   0x2c(%edx), %eax
    mov   %eax, _g_gbk_diag4        /* Pages 实读值 */
.Lrej1_go:
    jmp .Lwrp_pair_go          /* ECX 未被 div 破坏，无需恢复 */
.Lrej1:
    incl  _g_gbk_rej1
    jmp   .Lwrp_pair_go
.Lrej2:
    /* ★ rej1/rej2 在保存 idx16 之前触发，ECX 仍是原始值 —— 不能走 .Lrej_common
       的恢复逻辑（那会从 -0x8 读到垃圾）。直接进 pair_go。 */
    incl  _g_gbk_rej2
    jmp   .Lwrp_pair_go
.Lrej3: incl _g_gbk_rej3
        jmp .Lrej_common
.Lrej4: incl _g_gbk_rej4
        jmp .Lrej_common
.Lrej5: incl _g_gbk_rej5
        jmp .Lrej_common
.Lrej6: incl _g_gbk_rej6
.Lrej_common:
    /* ★ 所有拒绝路径也必须恢复 ECX = idx16（div 期间被 CPR 占用过），
       否则 .Lwrp_pair_go 会把垃圾写进 -0x290，导致页查找失败。 */
    mov   -0x8(%ebp), %ecx
    incl  _g_gbk_ren_reject
    jmp   .Lwrp_pair_go            /* 拒绝替换，保持原字体 */
.Lwrp_swap_ok:
    mov   _g_gbk_cjk_font, %edx
    cmpl  $4, 0x30(%edx)           /* NumPages > 4 */
    jbe   .Lwrp_pair_go
    mov   %edx, %esi
    mov   %edx, -0x294(%ebp)
    incl  _g_gbk_ren_swap
.Lwrp_pair_go:
    /* ---- 判别依据探针 v2：把 4 个候选值的"元组"做成直方图 ----
       候选：0x18(%ebx)、0x1c(%ebx)、-0x2b8(%ebp)=flags、-0x298(%ebp)=Canvas*
       日记与字幕只要有一项不同，就会出现第 2 个桶。
       每桶 16 字节 = {v18, v1c, vflags, vcanvas}；另用并行数组存计数。
       只用 EAX/EDX/ECX，全部压栈保护。 */
    push  %eax
    push  %edx
    push  %ecx
    push  %esi
    mov   $_g_gbk_sig, %esi        /* 元组表基址 */
    mov   $4, %ecx
.Lsig_scan:
    mov   0x18(%ebx), %eax
    cmp   (%esi), %eax
    jne   .Lsig_next
    mov   0x1c(%ebx), %eax
    cmp   4(%esi), %eax
    jne   .Lsig_next
    mov   -0x2b8(%ebp), %eax
    cmp   8(%esi), %eax
    jne   .Lsig_next
    mov   -0x298(%ebp), %eax
    cmp   12(%esi), %eax
    je    .Lsig_hit
.Lsig_next:
    /* 该槽为空（全零）-> 填入本轮元组，形成新桶 */
    cmpl  $0, (%esi)
    jne   .Lsig_next2
    cmpl  $0, 4(%esi)
    jne   .Lsig_next2
    mov   0x18(%ebx), %eax
    mov   %eax, (%esi)
    mov   0x1c(%ebx), %eax
    mov   %eax, 4(%esi)
    mov   -0x2b8(%ebp), %eax
    mov   %eax, 8(%esi)
    mov   -0x298(%ebp), %eax
    mov   %eax, 12(%esi)
    jmp   .Lsig_hit
.Lsig_next2:
    add   $16, %esi
    dec   %ecx
    jnz   .Lsig_scan
    jmp   .Lsig_done            /* 表满且无匹配：丢弃 */
.Lsig_hit:
    /* 命中：esi 指向元组，计数在并行数组里，索引 = (esi - base)/16 */
    mov   %esi, %eax
    sub   $_g_gbk_sig, %eax
    shr   $4, %eax
    incl  _g_gbk_sig_cnt(,%eax,4)
    jmp   .Lsig_done
.Lsig_done:
    pop   %esi
    pop   %ecx
    pop   %edx
    pop   %eax
    /* ---- 探针：上一层调用者（唯一还没试过的判别依据）----
       直接返回地址 4(%ebp) 恒为 0x...0E8E（日记与字幕共享），已排除。
       但 WrappedPrintNew 的 EBP 链完整：
         [EBP] = 调用者 F 的 EBP（prologue 的 push ebp / mov 0x4(%ebx),%ebp 保证）
         [[EBP]+4] = F 的返回地址 = 更上层的 UI 入口
       日记 UI 与字幕 UI 的上层入口必然不同，这一层应当能分开。
       4 槽直方图，只用 EAX/ECX/EDX/ESI，全部压栈保护。 */
    push  %eax
    push  %edx
    push  %ecx
    push  %esi
    mov   0(%ebp), %eax            /* F 的 EBP */
    test  %eax, %eax
    jz    .Lup_done
    cmp   $0x10000, %eax           /* 明显非法 -> 放弃（防野指针） */
    jb    .Lup_done
    mov   4(%eax), %eax            /* F 的返回地址 = 上层 UI 入口 */
    mov   $_g_gbk_up_h, %esi
    mov   $4, %ecx
.Lup_scan:
    cmpl  $0, (%esi)
    je    .Lup_empty
    cmp   (%esi), %eax
    je    .Lup_hit
    add   $8, %esi
    dec   %ecx
    jnz   .Lup_scan
    jmp   .Lup_done                /* 表满且无匹配：丢弃 */
.Lup_empty:
    mov   %eax, (%esi)
    movl  $0, 4(%esi)
.Lup_hit:
    incl  4(%esi)
.Lup_done:
    pop   %esi
    pop   %ecx
    pop   %edx
    pop   %eax
    /* ---- 探针：记录 FPlane（WrappedPrintNew 的 -0x60(%ebp)）的 R 分量 ----
       FPlane 来自 Canvas.DrawColor，日记与字幕可能不同。
       若不同 -> 可用它区分场景，选不同的白/棕页。
       4 槽直方图，每槽 (R的原始dword, 计数)。只用 EAX/EDX，保存/恢复。 */
    push  %eax
    push  %edx
    push  %ecx
    /* ★ FPlane 的精确位置（按 0x10020A9A 起的压栈序列算出）：
         入口 push %ebx 后 EBX = S-0x38（S = sub $0x10 之前的 ESP）
         [EBX+0x08] = font      （与 prologue 的 mov 0x8(%ebx),%esi 吻合）
         [EBX+0x14] = str       （与 cmpb $0x0,(%eax) 吻合）
         [EBX+0x28] = FPlane.R ─┐ 调用方 sub $0x10 后 movups 写入
         [EBX+0x2c] = FPlane.G ─┘
       注意 (%ebx) 只是保存的旧 EBX，不是参数。 */
    /* ---- 探针：入参字体 0x08(%ebx) 直方图 ----
       这是 WrappedPrintNew 的**形参**，我们从不改写它（我们只改 ESI 与
       -0x294 局部副本）。每个字符串的**每一次**调用都能读到真实入参，
       不像 -0x294 那样首字之后就被替换值污染。
       用途：验证「日记字体(JournalFont)」与「字幕字体(MediumFont)」是否
       在此处呈现为两个不同对象 —— 这是分流白/棕页的唯一可靠依据。 */
    push  %eax
    push  %edx
    push  %ecx
    mov   0x08(%ebx), %edx         /* 形参 font（原始，永不被改写） */
    mov   %edx, _g_gbk_argfont     /* 供日志比对：这是 D3b 真正被传入的字体 */
    test  %edx, %edx
    jz    1f
    mov   0x30(%edx), %eax         /* 该字体 NumPages —— 1= Dauphin_Grey(字幕) */
    mov   %eax, _g_gbk_argfont_np  /*              98= Dauphin16_Skinny(日记) */
1:
    mov   $_g_gbk_fin_h, %eax
    mov   $4, %ecx
.Lfin_scan:
    cmpl  $0, (%eax)
    je    .Lfin_empty
    cmp   (%eax), %edx
    je    .Lfin_hit
    add   $8, %eax
    dec   %ecx
    jnz   .Lfin_scan
    jmp   .Lfin_done
.Lfin_empty:
    mov   %edx, (%eax)
    movl  $0, 4(%eax)
.Lfin_hit:
    incl  4(%eax)
.Lfin_done:
    pop   %ecx
    pop   %edx
    pop   %eax
    mov   0x28(%ebx), %edx         /* FPlane.R（float 位模式） */
    mov   $_g_gbk_fp_h, %eax
    mov   $4, %ecx
.Lfph_scan:
    cmpl  $0, (%eax)
    je    .Lfph_empty
    cmp   (%eax), %edx
    je    .Lfph_hit
    add   $8, %eax
    dec   %ecx
    jnz   .Lfph_scan
    jmp   .Lfph_done
.Lfph_empty:
    mov   %edx, (%eax)
    movl  $0, 4(%eax)
.Lfph_hit:
    incl  4(%eax)
.Lfph_done:
    pop   %ecx
    pop   %edx
    pop   %eax
    /* ---- 白字页偏移（2026-10-29 红绿实验后的最终方案）----
       实验结论：日记与字幕读的都是同一个字体 exp12(Dauphin_Grey)，
       分流依据是**渲染路径**而非字体：
         D2  (Engine.dll ST.DrawText)                 = 日记 -> 页36..66(棕)
         D3b (EngineRenewal UCanvasNew::WrappedPrint) = 字幕 -> 页67..97(白)
       所以只在本路径（D3b）把 idx16 推 +31 页 = +7936，落在白页。
       D2 的三个 helper 完全不加偏移，日记自然吃棕页。
       ★ 页数守卫：字体不足 98 页时不加（否则越界）。 */
    /* ---- 白字页偏移（D3b = 字幕路径）----
       AeonsFonts.utx 的 exp12(Dauphin_Grey) 现在分两段：
         页 36..66 -> pkg19 (棕)   ← 未偏移者读到
         页 67..97 -> pkg21 (白)   ← 本路径 +31 页后读到
       ★ 页数守卫用「< 98」（不是 <=67）：98 页时必须执行偏移。 */
    mov   0x08(%ebx), %eax         /* 本路径真实字体 */
    test  %eax, %eax
    jz    .Lwrp_no_off
    /* ★★ 隔离实验：_g_gbk_off_on == 0 时**不加页偏移**，D3b 与 D2 读同一段页。
       用来判定「日记汉字是否也走 D3b」。 */
    cmpl  $0, _g_gbk_off_on
    je    .Lwrp_no_off
    cmpl  $98, 0x30(%eax)
    jb    .Lwrp_no_off
    add   $7936, %ecx              /* idx16 += 31*256 -> 页 67..97 */
    incl  _g_gbk_ren_white
    /* 探针：记录加偏移后的 idx16 与 CPP，用来判断 +7936 是否真的等于 +31 页 */
    mov   %ecx, _g_gbk_off_idx
    mov   0x08(%ebx), %eax
    test  %eax, %eax
    jz    .Lwrp_no_off
    mov   0x28(%eax), %eax         /* CPP */
    mov   %eax, _g_gbk_off_cpp
.Lwrp_no_off:
    /* ---- 诊断：记录调用者返回地址（区分日记 vs 字幕） ----
       4(%ebp) = 返回地址。只记两个不同来源 + 计数，够区分日记/字幕。
       ★ 只用 EAX；ECX=idx16、ESI=font、EBX=帧基址 全部保持不动。 */
    mov   4(%ebp), %eax            /* 返回地址 */
    cmp   _g_gbk_ren_ra0, %eax
    je    .Lwrp_hit0
    cmp   _g_gbk_ren_ra1, %eax
    je    .Lwrp_hit1
    cmpl  $0, _g_gbk_ren_ra0       /* ra0 空 -> 占 ra0 */
    jne   .Lwrp_try1
    mov   %eax, _g_gbk_ren_ra0
    jmp   .Lwrp_hit0
.Lwrp_try1:
    cmpl  $0, _g_gbk_ren_ra1       /* ra1 空 -> 占 ra1 */
    jne   .Lwrp_diag_done
    mov   %eax, _g_gbk_ren_ra1
    jmp   .Lwrp_hit1
.Lwrp_hit0:
    incl  _g_gbk_ren_rc0
    jmp   .Lwrp_diag_done
.Lwrp_hit1:
    incl  _g_gbk_ren_rc1
.Lwrp_diag_done:
    mov   %ecx, -0x290(%ebp)       /* idx16 落槽（续点/绘制尾都从此读） */
    movl  $0, -0x2c0(%ebp)         /* 复刻原 movl $0,-0x2c0（清 & 转义标志） */
    mov   %ecx, %eax               /* 续点 cltd/idiv 的被除数 */
    lea   1(%edi), %edx
    mov   %edx, -0x2b0(%ebp)       /* 字符游标 +1 -> 循环尾 INC 成 +2 */
    jmp   *_g_gbk_ren_j_1ffb5

.Lwrp_single:
    /* ---- DumpText 采样：单字节首字（可能整串都没 GBK 对 = 漏翻/编码异常）----
       只在「整串第一个字且是 ASCII」时记录一次，避免刷屏。
       计数 _g_gbk_miss_len 由 C 侧读；指针写 _g_gbk_miss_cur 供后台采样。
       ★ 不改任何被引擎依赖的寄存器；EDI 仍是 str[i] 游标。 */
    cmpl  $0, _g_gbk_miss_cur       /* 已有待采样本：不覆盖 */
    jne   .Lwrp_single_go
    cmp   $0x20, %al                /* 只记录可打印 ASCII 起点 */
    jb    .Lwrp_single_go
    cmp   $0x7F, %al
    jae   .Lwrp_single_go
    mov   %edi, _g_gbk_miss_cur
    incl  _g_gbk_miss_len
.Lwrp_single_go:
    push  -0x2c4(%ebp)             /* 复刻被覆盖的 6 字节 */
    jmp   *_g_gbk_ren_j_1ff47

    .balign 16

/* =====================================================================
 * D3c helper —— UCanvasNew::execTextSize 的逐字测长循环取字节点
 * 覆盖 EngineRenewal.dll RVA 0x20C80 起 11 字节：
 *   8A 14 37              mov  (%edi,%esi,1),%dl     ; DL = str[i]
 *   84 D2                 test %dl,%dl               ; '\0' -> 结束
 *   0F 84 FA 00 00 00     je   0x10020D85
 * （紧接的 0x20C8B `cmp $0xa,%dl` 是换行判断，**不在窗口内**，保持原样）
 *
 * 入口契约（已核对）：
 *   ESI = strdata 基址（0x20BD4 `mov 0x20(%ebx),%esi`，之后不被改）
 *   EDI = 字符索引 i（循环内唯一游标，0x20D1E `inc %edi`）
 *   EBX = .uc 栈帧基址（不可破坏）
 *   [EBP-0x48] = 缩放（后面的 mulss 用它）
 *   0x18(%ebx) = font（调用 0x1001fdc0 时 `mov 0x18(%ebx),%ecx`）
 *
 * 出口：
 *   GBK 对 -> [EBP-0x40]/[EBP-0x30] 由**直接调用量宽 helper**填好（等价于原
 *             `call 0x1001fdc0` 的结果），EDI += 1（循环尾 INC 成 +2），
 *             跳 0x20CA7（原 `call` 之后的统一出口，跳过 call 本身）
 *   单字节/终止 -> 原样继续：重新执行被覆盖的三条指令后跳 0x20C8B
 *
 * 为什么要自己调量宽 helper：原循环用 `call 0x1001fdc0`（单字节版）量宽，
 * 它对 CJK 只会取 b1 一个字节 → 宽度全错 → 字幕居中/换行错位。
 * 这里直接对 idx16 走同一套 page/chr → FFontCharacter 查表，拿真实 CJK 宽度。
 *
 * ★ 与 D3b 同纪律：不使用任何 VA 常量（EngineRenewal 可重定位）。
 * ===================================================================== */
    .globl _gbk_helper_tsize
_gbk_helper_tsize:
    incl  _g_gbk_ts_calls
    movzbl (%edi,%esi,1), %edx     /* b1 = str[i] */
    test  %dl, %dl
    jz    8f                       /* 终止符 -> 0x20D85 */
    cmp   $0x81, %dl
    jb    9f                       /* 单字节 -> 原路 */
    cmp   $0xFE, %dl
    ja    9f
    movzbl 1(%edi,%esi,1), %ecx    /* b2 */
    cmp   $0x40, %cl
    jb    9f
    cmp   $0x7E, %cl
    jbe   3f
    cmp   $0x80, %cl
    jb    9f
    cmp   $0xFE, %cl
    ja    9f
    sub   $0x80, %ecx
    add   $0x3F, %ecx              /* off = b2-0x80+0x3F */
    jmp   4f
3:
    sub   $0x40, %ecx              /* off = b2-0x40 */
4:
    movzbl %dl, %eax
    sub   $0x81, %eax
    imul  $0xC0, %eax, %eax
    lea   0x101(%eax,%ecx), %eax   /* idx16 */
    incl  _g_gbk_ts_pairs

    /* 两个输出槽清零（与 0x1001fdc0 入口一致），随后按 idx16 查 page/chr。
       借用 -0x14 / -0x18 两个槽（已核对：本函数循环内不用）。
       ESI/EDI/EBX 必须保持：ESI=strdata 基址、EDI=i、EBX=帧基址。 */
    movl  $0, -0x30(%ebp)          /* out1 = SizeU（宽） */
    movl  $0, -0x40(%ebp)          /* out2 = SizeV（高） */
    mov   %eax, -0x14(%ebp)        /* 暂存 idx16 */
    /* ★ 不做页偏移（同 D3b）：两个字体各自的 CJK 页已按场景染好颜色，
       直接用本路径传入的字体即可。 */
    mov   0x18(%ebx), %ecx         /* font（本路径真实字体） */
5:
    test  %ecx, %ecx
    jz    7f
    mov   0x28(%ecx), %eax         /* CPP */
    test  %eax, %eax
    jz    7f
    mov   %eax, -0x18(%ebp)        /* 暂存 CPP */
    mov   -0x14(%ebp), %eax        /* idx16 */
    cltd
    divl  -0x18(%ebp)              /* EAX=page, EDX=chr */
    cmp   0x30(%ecx), %eax         /* page < NumPages ? */
    jge   7f
    mov   0x2c(%ecx), %ecx         /* Pages 数组 */
    shl   $4, %eax                 /* page*16 */
    add   %ecx, %eax               /* &Page */
    cmp   0x8(%eax), %edx          /* chr < NumCharacters ? */
    jge   7f
    mov   0x4(%eax), %ecx          /* Page.Data（&FFontCharacter[0]） */
    shl   $4, %edx                 /* chr*16 */
    add   %ecx, %edx               /* &FFontCharacter */
    mov   0x8(%edx), %eax          /* rec+8  = SizeU */
    mov   %eax, -0x30(%ebp)
    mov   0xc(%edx), %eax          /* rec+12 = SizeV */
    mov   %eax, -0x40(%ebp)
7:
    /* 跳过 0x20CA7 的"小写回退"分支：它会对 dl=str[i+1]（GBK 尾随字节）做
       `lea -0x61; cmp $0x19` —— 尾随字节 0x61..0x7A 合法，会误判成小写字母
       而用错字形量宽。CJK 已自行解析完字形，直接进 0x20CD1（ECX 需为宽度）。 */
    mov   -0x30(%ebp), %ecx
    inc   %edi                     /* i += 1（循环尾 INC 成 i+2） */
    jmp   *_g_gbk_ts_j_20cd1
9:
    /* 单字节 / 非 GBK 尾随：DL 仍是 b1（非零），直接回原路 */
    jmp   *_g_gbk_ts_j_20c8b
8:
    jmp   *_g_gbk_ts_j_20d85

    .balign 16

/* =====================================================================
 * D2 观测桩：MinHook 在每个文本 exec 入口挂钩到下面的裸 thunk。
 * thunk 只做 `inc 计数` 然后跳 MinHook 提供的 trampoline（原函数入口），
 * 不碰任何寄存器/栈 —— 纯观测，不改变行为。
 * 用于判定日记 FillQuad 的 DrawText/TextSize 实际落到哪个 exec。
 * ===================================================================== */
    .text
    .balign 4
    .globl _gbk_thunk_drawtext, _gbk_thunk_colored, _gbk_thunk_textsize
    .globl _gbk_thunk_cdraw, _gbk_thunk_ctext, _gbk_thunk_clipped
_gbk_thunk_drawtext:
    incl  _gbk_nt_drawtext
    jmp   *_gbk_orig_drawtext
_gbk_thunk_colored:
    incl  _gbk_nt_colored
    jmp   *_gbk_orig_colored
_gbk_thunk_textsize:
    incl  _gbk_nt_textsize
    jmp   *_gbk_orig_textsize
_gbk_thunk_cdraw:
    incl  _gbk_nt_cdraw
    jmp   *_gbk_orig_cdraw
_gbk_thunk_ctext:
    incl  _gbk_nt_ctext
    jmp   *_gbk_orig_ctext
_gbk_thunk_clipped:
    incl  _gbk_nt_clipped
    jmp   *_gbk_orig_clipped
/* D3-1b: 原生字幕入口（Engine.dll RVA 0xD29B0）计数观测桩 */
_gbk_thunk_native_subtitle:
    incl  _gbk_nt_native_subtitle
    jmp   *_gbk_orig_native_subtitle

/* =====================================================================
 * D2 诊断全局（C 侧 winmm_proxy.c 声明 extern volatile unsigned long）。
 * 首个 GBK 对解码时写入一次，hook_thread 起轮询线程打印。
 * ===================================================================== */
    .data
    .balign 4
    .globl _g_gbk_flag, _g_gbk_lead, _g_gbk_trail, _g_gbk_idx16
    .globl _g_gbk_font, _g_gbk_src
    .globl _g_gbk_draw_n, _g_gbk_size_n
_g_gbk_flag:  .long 0
_g_gbk_lead:  .long 0
_g_gbk_trail: .long 0
_g_gbk_idx16: .long 0
_g_gbk_font:  .long 0
_g_gbk_src:   .long 0
_g_gbk_draw_n: .long 0
_g_gbk_size_n: .long 0

/* D3: Canvas 路径 GBK 解码诊断 + 字幕字体替换 */
    .globl _g_gbk_cjk_font, _g_gbk_canvas_font
    .globl _g_gbk_canvas_pairs, _g_gbk_canvas_measure_n, _g_gbk_canvas_draw_n, _g_gbk_canvas_size_n
_g_gbk_cjk_font:      .long 0   /* 已烘 CJK 的 UFont*（ST 路径首次解出 GBK 对时抓取） */
_g_gbk_canvas_font:   .long 0   /* Canvas 路径第一次 GBK 对看到的原始字体（Corp: MedFont） */
_g_gbk_canvas_pairs:  .long 0   /* Canvas 三处 helper 合计解出的 GBK 对数 */
_g_gbk_canvas_measure_n: .long 0
_g_gbk_canvas_draw_n:    .long 0
_g_gbk_canvas_size_n:    .long 0
    .globl _g_gbk_canvas_draw_calls
_g_gbk_canvas_draw_calls: .long 0  /* helper B 无条件入口次数（画侧补丁是否被走到） */

    .globl _g_gbk_draw_calls, _g_gbk_draw_high, _g_gbk_draw_seen
    .globl _g_gbk_draw_str, _g_gbk_draw_i, _g_gbk_draw_font
    .globl _g_gbk_probe_on, _g_gbk_probe_cnt
    .globl _g_gbk_draw_b0, _g_gbk_draw_b1, _g_gbk_draw_b2
_g_gbk_draw_calls: .long 0   /* helper 入口次数（无条件） */
_g_gbk_draw_high:  .long 0   /* 画侧见到的 >=0x80 字节次数 */
_g_gbk_draw_seen:  .long 0   /* 首次高位字节快照已抓标志 */
_g_gbk_draw_str:   .long 0
_g_gbk_draw_i:     .long 0
_g_gbk_draw_font:  .long 0
_g_gbk_draw_b0:    .long 0
_g_gbk_draw_b1:    .long 0
_g_gbk_draw_b2:    .long 0
_g_gbk_probe_on:   .long 0   /* 逐次 execDrawText 记录开关（C 侧设） */
_g_gbk_probe_cnt:  .long 0   /* 已记录的调用次数 */

/* D3b: UCanvasNew 路径诊断 + 续点跳板（由 C 侧按实际基址写入） */
    .globl _g_gbk_ren_calls, _g_gbk_ren_pairs, _g_gbk_ren_swap
    .globl _g_gbk_ren_j_1ffb5, _g_gbk_ren_j_1ff47
_g_gbk_ren_calls: .long 0   /* helper 入口次数（无条件） */
_g_gbk_ren_pairs: .long 0   /* 解出的 GBK 对数 */
_g_gbk_ren_swap:  .long 0   /* 成功换成 CJK 字体的次数 */
    .globl _g_gbk_ren_white
_g_gbk_ren_white: .long 0   /* 白字页偏移实际生效次数（>0 才算双调色板真跑起来） */
    .globl _g_gbk_ren_fp
_g_gbk_ren_fp: .space 64       /* 4 槽 × (ptr,cnt,scaleX,scaleY) */
    .globl _g_gbk_ren_reject
_g_gbk_ren_reject: .long 0     /* 字体有效性校验拒绝次数（状态机降级） */
    .globl _g_gbk_rej1, _g_gbk_rej2, _g_gbk_rej3
    .globl _g_gbk_rej4, _g_gbk_rej5, _g_gbk_rej6
_g_gbk_rej1: .long 0   /* NumPages 越界 */
_g_gbk_rej2: .long 0   /* Pages 空 */
_g_gbk_rej3: .long 0   /* page >= NumPages */
_g_gbk_rej4: .long 0   /* chr >= NumCharacters */
_g_gbk_rej5: .long 0   /* Page.Data 空 */
_g_gbk_rej6: .long 0   /* FFontCharacter.Texture 空 */
    .globl _g_gbk_diag_done, _g_gbk_diag1, _g_gbk_diag2
    .globl _g_gbk_diag3, _g_gbk_diag4
_g_gbk_diag_done: .long 0
    .globl _g_gbk_need_reload
_g_gbk_need_reload: .long 0   /* 1 = helper 检测到字体指针失效，请 C 侧重载 */
    .globl _g_gbk_fp_h
_g_gbk_fp_h: .space 32         /* 4 槽 × (FPlane.R dword, count) */
    .globl _g_gbk_fin_h
_g_gbk_fin_h: .space 32        /* 4 槽 × (0x08(%ebx) 形参字体指针, count) */
    .globl _g_gbk_len_cnt, _g_gbk_len_last
_g_gbk_len_cnt:  .space 16     /* 4 档串长计数：<16 / <64 / <256 / 256+ */
_g_gbk_len_last: .long 0       /* 上次统计过的串指针（逐字调用去重） */
    .globl _g_gbk_argfont, _g_gbk_argfont_np
_g_gbk_argfont:    .long 0     /* 0x08(%ebx) 最近一次形参字体 */
_g_gbk_argfont_np: .long 0     /* 该字体 NumPages（1=字幕字体 98=日记字体） */
    .globl _g_gbk_up_h
_g_gbk_up_h: .space 32         /* 4 槽 × (上层 UI 返回地址, count) */
    .globl _g_gbk_ren_pg
_g_gbk_ren_pg: .space 16       /* D3b 页号四档：<36 / 36-66 / 67-97 / >=98 */
    .globl _g_gbk_off_idx, _g_gbk_off_cpp
_g_gbk_off_idx: .long 0        /* 加偏移后的 idx16（最近一次） */
_g_gbk_off_cpp: .long 0        /* 该字体的 CPP */
    .globl _g_gbk_off_on
_g_gbk_off_on: .long 0          /* ★0=不加 +31 页偏移。
       字库已改为「页 0..95 全真实字形」（script/font_rebuild_12x18.py），
       页 67..97 不再是 36..66 的镜像；若仍加 +31，D3b 会读到别的字的字形。
       双色改由**字体对象**承载（日志实证 D2=026b6bd0 / D3b=026b67c0 不同）：
         exp0  JournalFont -> 棕纹理 exp18
         exp12 MediumFont  -> 白纹理 exp20
       => 日记棕 / 字幕黑底白 保持不变。 */
    .globl _g_gbk_y_h
_g_gbk_y_h: .space 32          /* 4 槽 × (Canvas.CurY 原值, count) */
    .globl _g_gbk_clip_h
_g_gbk_clip_h: .space 32       /* 4 槽 × (ClipX<<16|ClipY, count) */
    .globl _g_gbk_sig, _g_gbk_sig_cnt
_g_gbk_sig:     .space 64      /* 4 槽 × 16B = {0x18(%ebx), 0x1c(%ebx), flags, canvas} */
_g_gbk_sig_cnt: .space 16      /* 4 × long 计数 */
_g_gbk_diag1: .long 0   /* font 指针 */
_g_gbk_diag2: .long 0   /* NumPages */
_g_gbk_diag3: .long 0   /* CPP */
_g_gbk_diag4: .long 0   /* Pages */
    .globl _g_gbk_miss_cur, _g_gbk_miss_len
_g_gbk_miss_cur: .long 0       /* 未命中字符串指针（DumpText 用，仅首字节快照） */
_g_gbk_miss_len: .long 0       /* 未命中记录条数 */
    .globl _g_gbk_ren_swap_on
    .globl _g_gbk_d2_on
_g_gbk_d2_on: .long 1  /* 1=正常解码（默认）；0=隔离实验（禁止用于交付） */
_g_gbk_ren_swap_on: .long 0  /* 0=不换字体（数据层已给每个字体自带 CJK 页）
                                1=启用运行时替换（旧方案，会依赖 D2 先捕获，
                                  字幕先出现时 swap=0 -> 汉字不显示，已废弃） */
    .globl _g_gbk_ren_ra0, _g_gbk_ren_ra1, _g_gbk_ren_rc0, _g_gbk_ren_rc1
_g_gbk_ren_ra0: .long 0   /* 第一个调用者返回地址 */
_g_gbk_ren_ra1: .long 0   /* 第二个调用者返回地址 */
_g_gbk_ren_rc0: .long 0   /* ra0 命中次数 */
_g_gbk_ren_rc1: .long 0   /* ra1 命中次数 */
_g_gbk_ren_j_1ffb5: .long 0 /* 续点 1FFB5 的运行时地址 */
_g_gbk_ren_j_1ff47: .long 0 /* 续点 1FF47 的运行时地址 */

/* D3c: execTextSize 测长面 */
    .globl _g_gbk_ts_calls, _g_gbk_ts_pairs
    .globl _g_gbk_ts_j_20c8b, _g_gbk_ts_j_20ca7, _g_gbk_ts_j_20cd1, _g_gbk_ts_j_20d85
_g_gbk_ts_calls: .long 0    /* helper 入口次数（无条件） */
_g_gbk_ts_pairs: .long 0    /* 解出的 GBK 对数 */
    .globl _g_gbk_ts_white
_g_gbk_ts_white: .long 0    /* 测长侧白字页偏移生效次数（须与绘制侧同量级） */
_g_gbk_ts_j_20c8b: .long 0  /* 原路续点（跳过已复刻的三条指令） */
_g_gbk_ts_j_20ca7: .long 0  /* call 之后（保留，供调试） */
_g_gbk_ts_j_20cd1: .long 0  /* CJK 直落点：ECX=宽度 */
_g_gbk_ts_j_20d85: .long 0  /* 串尾出口 */

    .globl _gbk_nt_drawtext, _gbk_nt_colored, _gbk_nt_textsize
    .globl _gbk_nt_cdraw, _gbk_nt_ctext, _gbk_nt_clipped
    .globl _gbk_orig_drawtext, _gbk_orig_colored, _gbk_orig_textsize
    .globl _gbk_orig_cdraw, _gbk_orig_ctext, _gbk_orig_clipped
    .globl _gbk_thunk_native_subtitle, _gbk_nt_native_subtitle, _gbk_orig_native_subtitle
_gbk_nt_drawtext:  .long 0
_gbk_nt_colored:   .long 0
_gbk_nt_textsize:  .long 0
_gbk_nt_cdraw:     .long 0
_gbk_nt_ctext:     .long 0
_gbk_nt_clipped:   .long 0
_gbk_orig_clipped: .long 0
_gbk_orig_drawtext: .long 0
_gbk_orig_colored:  .long 0
_gbk_orig_textsize: .long 0
_gbk_orig_cdraw:    .long 0
_gbk_orig_ctext:    .long 0
_gbk_nt_native_subtitle: .long 0
_gbk_orig_native_subtitle: .long 0
