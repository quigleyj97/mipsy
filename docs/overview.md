# Overview

The MIPS processor is a multistage pipelined RISC CPU with a large register
file, used in a variety of applications from scientific computing to 3d
rendering and video games. It now lives on mainly in embedded and rad-hard
applications, but remains of academic interest for it's simplicity and
conceptual similarity to modern superscalar architectures like ARM64. (Gerry, 2-2)

## Instruction Pipeline

The instruction pipeline is divided into 5 sequential steps:

1. Fetch
2. Decode
3. Execute
4. Memory
5. Write-back

### Fetch

The fetch stage is rather self-explanatory, this is when the CPU reads the
instruction into the decoder from the instruction cache. This is based on the
program counter, and the cache is populated from main memory.

### Decode

In this stage, the instruction opcode is decoded into individual control signals
that direct the rest of the CPU's components, such as which operation the ALU is
supposed to execute or which register is supposed to latch in a value.

### Execute

This is where instructions are actually executed in the ALU. The ALU is fed from
the decode (for immediate mode arguments) and from any selected registers, if
applicable, and the result is made available to the next stage

### Memory

Updates to the write-through data cache are made here, if relevant, storing
the result of an instruction or reading a cached memory address to provide to
the next stage.

### Write-back

The result of the instruction's execution or memory stage (depending on the
instruction) is written back to the register file here.

## Register file

The MIPS R2000 has 32 32-bit registers (MIPS Assembly Language Instruction Set
Documentation). These registers are:

| Register Index   | Symbolic Name | Description                |
| --               | --            | --                         |
| `0`              | `zero`        | Hardwired to all 0s        |
| `1`              | `at`          | Reserved for the assembler |
| `2`              | `v0`          | Result register 1          |
| `3`              | `v1`          | Result register 2          |
| `4`              | `a0`          | Argument register 1        |
| `5`              | `a1`          | Argument register 2        |
| `6`              | `a2`          | Argument register 3        |      
| `7`              | `a3`          | Argument register 4        |
| `8`              | `t0`          | Temporary register 0       |
| `9`              | `t1`          | Temporary register 1       |
| `10`             | `t2`          | Temporary register 2       |
| `11`             | `t3`          | Temporary register 3       |
| `12`             | `t4`          | Temporary register 4       |
| `13`             | `t5`          | Temporary register 5       |
| `14`             | `t6`          | Temporary register 6       |
| `15`             | `t7`          | Temporary register 7       |
| `16`             | `s0`          | Saved register 0           |
| `17`             | `s1`          | Saved register 1           |
| `18`             | `s2`          | Saved register 2           |
| `19`             | `s3`          | Saved register 3           |
| `20`             | `s4`          | Saved register 4           |
| `21`             | `s5`          | Saved register 5           |
| `22`             | `s6`          | Saved register 6           |
| `23`             | `s7`          | Saved register 7           |
| `24`             | `t8`          | Temporary register 8       |
| `25`             | `t9`          | Temporary register 9       |
| `26`             | `k0`          | Kernel register 0          |
| `27`             | `k1`          | Kernel register 1          |
| `28`             | `gp`          | Global data pointer        |
| `29`             | `sp`          | Stack pointer              |
| `30`             | `fp`          | Frame pointer              |
| `31`             | `ra`          | Return address register    |

### Special purpose registers

| Symbolic Name | Description                |
| --            | --                         |
| `HI`          | Multiplier high register   |
| `LO`          | Multiplier low register    |
| `PC`          | Program counter.           |

## Opcodes

### Opcode formats

Opcodes for the MIPS ISA come in 3 different formats (Gerry, 3-1):

 - Immediate mode instructions
 - Jump instructions
 - Register instructions

#### Immediate mode format

Immediate mode instructions include a 16-bit word that's meant to supply a hard-
coded argument for an opcode. They are laid out thusly:

| 31...26 | 25...21 | 20...16 | 15...0 |
| --      | --      | --      | --     |
| `op`    | `rs`    | `rt`    | `imm`  | 

#### Jump format

Jump instructions are for jumps, and are laid out like this:


| 31...26 | 25...0            |
| --      | --                |
| `op`    | target address    |

#### Register format

Register instructions are for anything that affects or changes a register,
including all the ALU instructions. They are laid out like this:


| 31...26 | 25...21 | 20...16 | 15...11 | 10...6 | 5...0 |
| --      | --      | --      | --      | --     | --    |
| `op`    | `rs`    | `rt`    | `rd`    | `re`   | `func`|

### Instruction types

The instructions themselves come in 5 different varieties (2-4), using the above
opcode formats.

#### Load/Store

L/S instructions operate on main memory, and can move data between memory and
registers. They cannot execute logic. All L/S instructions are in the Immediate
format.

#### Computational

Computational instructions tell the CPU to perform some calculation in the ALU,
such as logical shifts or addition. They can be in either Immediate or Register
formats.

#### Jump/Branch

Jump instructions can take either the Immediate format, where they represent a
jump to an address calculated from the PC and a 26-bit relative address, or in
the Register format, where a register specifies an absolute 32-bit address to
jump to. Branch instructions are in the Immediate format, and take a relative
16-bit address to jump to.

#### Coprocessor instructions

Coprocessor instructions are frequently given mnemonics ending in `z`, like
`MTCz`, with `z` standing for one of 4 coprocessors targetted. These
instructions target a specific coprocessor and can be used to interface with
them. Coprocessors higher than 0 are not guaranteed to be available on any
given MIPS system. Coprocessor 0 is always the System Control Coprocessor, and
is hosted on the same chip.

#### Special instructions

These are Register type instructions for syscalls and breakpoints.

## Coprocessors

The MIPS architecture supports coprocessors that share a bus with the main CPU,
and can fill a variety of roles like floating point calculation or to support
geometry transformations. The first one is the System Control Coprocessor, and
is on the same die as the CPU.

### COP0

The system control processor is responsible for memory virtualization and
exception handling, supported by a translation lookaside buffer and a set of
control registers. (2-10)

#### Register file

| Register Index   | Symbolic Name | Description                            |
| --               | --            | --                                     |
| `0`              | `EntryHi`     | TLB entry high                         |
| `1`              | `EntryLo`     | TLB entry low                          |
| `2`              | `Index`       | TLB index register                     |
| `3`              | `Random`      | Pseudorandom TLB index                 |
| `4`              | `Status`      | Mode, interrupts, and processor status |
| `5`              | `Cause`       | Reason for the last exception          |
| `6`              | `EPC`         | PC when the last execption occurred    |
| `7`              | `Context`     | Pointer to kernel page table           |
| `8`              | `BadVA`       | Most recent bad virtual address        |
| `9`              | `PRId`        | Hardcoded processor info               |

#### Virtual memory

COP0 handles laying out the virtual memory space and mediating between it and
physical address space. The MIPS R2000 supports 4gb of address space, and it is
divided into 2gb chunks. One is reserved for the kernel, while the other is user
space. A write-through TLB accelerates reads and writes into main memory for
mapped addresses, intended for multitasking operating systems to allow each
process fast access to it's physical memory space. (2-11)

| Address start | Address end   | Segment | Size  | Description                         |
| `0x0000_0000` | `0x7fff_ffff` | `kuseg` | 2gb   | Userspace addresses                 |
| `0x8000_0000` | `0x9fff_ffff` | `kseg0` | 0.5gb | Cacheable unmapped kernel space     |
| `0xa000_0000` | `0xbfff_ffff` | `kseg1` | 0.5gb | Uncacheable unmapped kernel space   |
| `0xc000_0000` | `0xffff_ffff` | `kseg2` | 1gb   | Cacheable mapped kernel space       |

`kseg0` and `kseg1` virtual addresses always map to the same physical address
range, in `0x0000_0000` to `0x1fff_ffff`, and do not map through the virtual
memory TLB. The only difference between the two is whether they are eligible to
be cached by data/instruction caches. `kseg2`, on the contrary, is mapped by the
virtual memory TLB and can point to anywhere in physical memory.

#### Virtual address segment mapping

The 3 most significant bits of the address dictate the segment that the address
is read from (4-1). If the most significant bit of the virtual address is 0,
this always maps to `kuseg`. If the 3 MSBs are `0b100`, this always maps to
`kseg0`. If the 3 MSBs are `0b101`, this always maps to `kseg1`. If the first
2 MSBs are `0b11`, this maps to `kseg2`. The 20 MSBs together define the
"virtual page number", while the 12 least significant bits define the aligned
physical address offset within that page.

#### Translation Lookaside Buffer

The TLB has 64 pages of 4kb each (4-4), and is key to how virtual addresses are
managed by the kernel. Each entry includes the VPN, as well as a 6-bit process
ID, a physical page frame number (similar to VPN but for real memory), and 4
status flags: N (whether the address is cacheable), D ("dirty", but more
precisely whether the page is writable), V (whether this TLB entry is valid or
not. If not, accessing it will trigger an exception), and G (whether this TLB
entry is global to all processes, or requires an exact PID match). In kseg2, G
lets the kernel access mapped memory without needing to care about the PID.
