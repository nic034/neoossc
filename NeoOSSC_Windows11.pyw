#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""NeoOSSC Windows 11 x64, émulateur et banc de recette OSSC Classic 1.22-aud.

Double-cliquer sur le fichier avec Python 3.11+ et Tk. Le mode rapide utilise
Unicorn. Le banc RTL prépare Verilator et les sources dans le cache utilisateur.
Les sources C++/HDL du banc et leurs licences sont embarquées dans ce fichier.
Pour extraire ces sources ou piloter le banc en ligne de commande, voir --help.
"""

import argparse
from base64 import b85decode
from contextlib import contextmanager
from datetime import datetime
from functools import partial
import hashlib
import io
import json
import os
from pathlib import Path
import platform
from queue import Empty, SimpleQueue
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import time
from types import SimpleNamespace
from urllib.request import Request, urlopen
from uuid import uuid4
import zipfile

VERSION = "2026.11.22"
UPSTREAM_COMMIT = "e800f095dee6954a38f652b0bd08e6915eab100a"
UPSTREAM_URL = "https://github.com/marqs85/ossc.git"
FIRMWARE_RELEASE = "https://github.com/marqs85/ossc/releases/download/v1.22/"
FIRMWARE = {
    "ossc_1.22-aud.bin": (402552, "69bf03c86ba873c90a5ebcdbef104bd7707253351f03d42ffd925463fb9d5d76"),
    "ossc_1.22-aud.jic": (2097377, "ca500e4fe1f99543ddeb5cb929fdb87154495bc2653560c8ba203c0491fd11e0"),
}
MSYS_URL = "https://github.com/msys2/msys2-installer/releases/download/2026-11-20/msys2-base-x86_64-20261120.sfx.exe"
MSYS_SIZE = 42938808
MSYS_SHA256 = "4f6dadfdb2c9be5fc1938e30b635cb72bb4344c35e8b6fd225bc3250fcab5897"
MSYS_BASH = "usr/bin/bash.exe"
MSYS_BASE = (MSYS_BASH, "usr/bin/pacman.exe", "usr/bin/msys-2.0.dll")
TOOL_FILES = {
    "git": ("usr/bin/git.exe",), "make": ("usr/bin/make.exe",),
    "perl": ("usr/bin/perl.exe",), "g++": ("ucrt64/bin/g++.exe",),
    "verilator": ("ucrt64/bin/verilator", "ucrt64/bin/verilator_bin.exe"),
}
MSYS_TOOLS = tuple(file for files in TOOL_FILES.values() for file in files)
MSYS_PACKAGES = "git make perl mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-verilator"
UNICORN_WHEELS = {
    "win32": (
        "https://files.pythonhosted.org/packages/70/3d/de7be9bd1addabe6d8a1369381f8a080400c349850e978689c5e18287957/"
        "unicorn-2.1.4-cp37-abi3-win_amd64.whl", 15943079,
        "d7107500c64ce5c168fbff6bef9485b5db1350050036f4cea568650cf8bdbdf5", "unicorn.dll",
    ),
    "linux": (
        "https://files.pythonhosted.org/packages/e7/df/ded5e3684c2d7600b30cc8a7530277b8cb36644a1a9d34cade7ebb45604c/"
        "unicorn-2.1.4-cp37-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl", 16436886,
        "9d6e6dea140560de4ebd8446661f7ef84a357d428c14a3ef09dacd306ec8c239", "libunicorn.so.2",
    ),
}
COMPONENTS = {
    "msys2": "MSYS2 UCRT64", "git": "Git", "make": "GNU Make", "perl": "Perl",
    "g++": "Compilateur C++", "verilator": "Verilator", "rtl": "Sources OSSC",
    "bin": "Firmware BIN", "jic": "Firmware JIC", "engine": "Moteur natif RTL", "fast": "Moteur rapide",
}
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

# Cache identity for the native sources and build flags. Bump it with any
# change to those inputs. GUI and functional simulator changes keep the binary.
RTL_SOURCE_ID = "51eeb6890b82860b960e4673e1f6360c47c3432e687b9bcaf8277b0a962e71dd"
# The generator appends PAYLOAD_SHA256 and PAYLOAD here.
PAYLOAD_SHA256 = "d7974a627081c59ffebffb324858e944f72e21a4f3b31b4529442c245681d006"
PAYLOAD = (
    b"P)h>@6aWAK2mk;8Apo(Xm_5<}000~T000vJ003-hV`Xl0Wpgi1PgF@mMJ{xBbS;lNZo@DTM0=lNFJO_Pq*!q4-YFEMUy>_v0e%uL"
    b"l_0lIWT%`D25;_EUYF$t(lC3BB@;Y!-x+hp-Gim<LU+3V_bdusA++`(SEV*?VYi(tNo96=7*(cHM4bAw5;rwZX11%gcJgMNH6nVv"
    b"5cy%${cw5Frti(DaXh^Rg2;}t5Uiy_@bSDijw<-Xzyh3I+&vvY!k&Pe!15!F(mPd-WdkXDb<{nkO683+#^;%5B7l{^m+u@49!qO2"
    b"2@=*%nJ0Bn12$;5!PoJ=JN*JsO9KQH000080000X0DSd#W>7Bx085Dg02crN0BmVvWo~n2b1zR*Q$sCBP)sc|E_8Tw#a&x-+s2Z9"
    b"pI?FEi=`@9j+1keJ#i{kv`oj`BTHIIwvXQyB!(i^Ai%{%H22qUf89M7fTWVzmrd=~u_R!or>E~XB+21_e_Ve`{+M0Q?xt7C?Wea_"
    b"^UH+(e|CL8Gs*G)KHH`(>MHpuO@91G^6!0RlOKQh;TL0)%X+(SipO=AoL!#tFO&C;waI<G>ULRUllOIB<yl8>r^&opUL?P*yKejI"
    b"t5>Ubbx}8uuYNbl?8!F!niehEWNVvE(RDUYx;k0X>Pc4RNnW&FQ!M(<CiLur*4yBZg>6kzuaa&}Z<fW<R;^9)df9Jm)ujnNpDfo|"
    b"^;lGoNzq~Xs_v4kEbE=kFU+aq@_)CD%{GhD;;DzV6|C9HHd&e6_6yoAxzZhJ-7Hzru~UY)w5!fTv#J}@I%MD|b+@)n@~x=y7NGCy"
    b"=39H=Hqp0Qyq0Y0wo8t@yKS;%S1bt*emTKkbK4e=mCX%dt;@dA<GXC1?CZW^!18(ne70-15~IZu;;cfDByaZwebqHt+oh)a(-Rj}"
    b"XRBQ9>9Nn6jDEJ`9nHaxgnV2f$cfLN(Q)d>CfmGxNegWNdfU@0bX|?zWCcBi<pK_Y87xwCZPK^25`q4OFb{}NlO8>ZC(JWv@+c>$"
    b"a0<8M8^Drnw<S><?cCNlS61!yHh?|?wX|6aWPlQZ`o*3h%=&I!GmKyBK3QfJuY|v06~>mHzojG8HB-WuwXKpJA!2K@ZvY1v@bIMg"
    b"6VBJzm2Dc(HepV2o`S;7wxKi8o;S4o@zV~eCK;f<TW1|E(yX&5A(4oLB2E+rJb*7b)9Y>?h5TuSO;W6|WU?#T^?B;IpffCO@r0NA"
    b"W{D+po6tP~QIED`rsWsSj_8Yij9$ev5gGgK>2=&T!L}6Wut=3uc4rvQfN#L*m-|-LJHKvTV@;+R!msjYjaNIn?1ai$?6rIwl@%Or"
    b"8~a3(M<@e?OE}AIwZ|Rd5VEGc2spF$oBoNpvu_%(RKw?yr!H77&`sC4csz(pF-zNY#2bXZc1w&@EQ+$|a2bl`qqh`eDaH213KU30"
    b"pBF2T<gbV85m@*g4jmH$ScK2Wn0ZfY+3(qAThhAELD2Tgb>MhH-P&RmLqBx|V}!XoSy?^orYC;fW-a}#0xXOeyDVtIicrWW$~M+0"
    b"T<rm2<;r=y(1^t8?L9MH>Yg?c=?S(xRnj_BA{P%-yC!mB%2q-lz11cygSa<LO!Tk9kqP7J9Z^SFZ$TOifC?oMw6|Bs$cq@JTPNL)"
    b"sH3yn_E&TE`kcsy<X*?RMszQbGq_w(_Sui;gmV%RLSGO}%KYZBcye@C+D8%&taV$~@v3&y_y%dYS1cWsQ2ec9*W91#1@EgO?}a-K"
    b"%U?bw9dSu=vLX3rzi&$jcjIoNv7(+ycs9@_dnN^jdLUgcWa9;qpNN0n)c8$Xy5q22WB<D^8mstb_zPlHuYeYoh@$yMzsg!8!X!`S"
    b"76q(=<ujQ98(amc9T*VwR@NzQ@`PkC*)Db8(y^c!1QL)t#6dxS@cS{|?&}RBtymtB!jKknt|VL11I&Shrw%HQ&fWBtIXuRQx$#1g"
    b"Gi?!*WhDXBKd$+aO;+_QG9QQu8l#e~ty#)IrxUWFGhsf_hIG}{vfgZoISB(winK^pKmr(dzeGuT6Oo=cBAG>&CGDO_c|&V14XsRk"
    b"Qw7nm087-%W#7QSkj=;r6J*wTzwE>`BI}7rIPXav1LyP>gh@e5z=VW^Xf1)i6S`u{k5zkL0jt|Cqw@?!>&}Y03zq?eD25$^K~gN{"
    b">oti;kr8T*S*6#S*vo-RJIwWDo`|xBK%?I+=t`@uP%Nu0LAV1`Ff{mkP6V9gAS+@Rm|FrBE%sD6X5}s2n^<bq<90o9m;gJ`Ld&|!"
    b"X)6&oBf&046?1q|0lqY`FwmXY1~R)f0Y(7PLS!@YQA)OXJPB^`XUM(#j{em`UiM`k>~HsgY8c`sf<#3L$d5${Q^P9Qel<ihn=>!B"
    b"eY3^EL7&8iO)KU;6HVQ!gwJbM&oDZeHJ|Dt7m_56Mz~LM5NRV1JAlO0V+@H^?+?Dj5e#b)x_nErm2UnCgho%0&1Ji+*<YxoAeI2`"
    b"D~KZ!+`W@V#_dO3s6wT0W!uOKa9dY(^%AgnPeF-X^$uHHH8DlU@&Kd=Ax^9r$#D=2WTnWDC0oYyC~o7lFZ3|G`*@#Buiqt?H`njx"
    b"5A&Prdp!KZ1*x-DQOS<{{^TLjF%vOQ`F<T2{p9)Rq!lg;d9QLJ2KUBhbSkg!UX}%2L7DATu8T=c8x4Ic!=6p5qJ>D%ZVDiYSQE;O"
    b"j4uzjC3lYz9fJ)U-|v~R1ca@xJ{nP{-cr#T2Yr&vGTKZZ5zjEs>B?JHG0B8f?u4G2=nJ-;@Rdx0Q8OXP_MnDX#u2>aD`!>lKUu&x"
    b"k=aC4GA$yo38I|m%=RY?syy2=+u?_8)^zS3@QxvtAv(|6HLge$CPaF$E`o88DuxN`m8ugqVByDAhD^YvSS2dy>D+zE`hkHfK<i}*"
    b"Oeo-y5}PPY2KGVW{3^Bv`CpR-`&W1n8^=#EGN#F7S<_nd41PCJRM<iRChn^Io_g8Q^1QlHJ4*lTkqqw69*JEK@tiZ6u$LhEk+nib"
    b"ehPl7dt&nldpnkaEI`CYrfY}bBsf|N(j@IbKb8ek8+@mtTH!V<i$ozfmQPE5BHR%%1BvPH&~5ZTcG-6t^8n8qCnOVZ#Nn?n#EYj)"
    b"EOgx2t)3HvK$^eoNf~-MVg_>Lj1No8=`oX7sE~uFgpoaEMaiIw@ou)v?P8!3;kB@ZNUT=0GF$|{Ea=lGaX*M<cD5}2O%RTr?3moa"
    b"r{H<D68sTZHrNW=>(U0quWk+B0xT-^K*dWTEPP~}p(1o;Y`n_7W~>*X_+U$!%qt#Js2zZj8;1qkk^S1j?&k1@7}FYh68H%-LbFxa"
    b"=gG<j{0p+sEaW!X$a@kR)2-+iT-6oZ>(@0*j&@?yCt~YBC{Ns7y}V3ztO}=5X`xL~SytDuArRnNkt+925&R3kvxF=B-htdI-rxHf"
    b"rlU&|cTBPLyiu=`^h^m>X(K*_zEG%%%oY!sEiQE61Z>N~Qn1Qv@VY@TJGCN^vdc#5sIWV|7#}<g0(`#W;8(Z@(zLA@2DGh&hxm|0"
    b"0Ax+)BAmA@mV>Uz3~_9qinA*ir;9-xL_`d)w6T_*SO~_3{@TzQOc<{($V*_?^AfJ7)A^IgADyVH9E&3{3lJ0{8ApHK4CFk=w}dTY"
    b"W)%;kgHpO#{Fh}3j^zVy!S;}yjaxJu2;O^`s#%jKbBDC>dW1;fM-j*c|Bc+!0(O`fyI3KIO+nC;DVc#a>qpXg^s{?_T(&yjBYKfK"
    b"R4y~I68%Q4n0GAc1xd{I%f8Hfv~2@4lw|$&*&~7>m4Iguy(2;^_hO7?o0^^r9xfl7C98@Tw?w$3dv<S#pcYLAp*9iis8TtY5z3=p"
    b"eW-3VUbpg7ASH5R>e4FZpJnF~edV`vhlGkQhU9|Y56QXZx9m}b{KxFS2nm-YuIkE%#l5oxsT52C+JGN7(c{eHi*wRY%@YJ^CAO9b"
    b"RyENB!0IFtDi8Jr>l3LVOe7Y5a!5FQVFDak6#iM&N$r6`NkpNDE(sw--~kaEGZ{fKQL+Kc)wJn%f=fx2m;;Z(R%6GEB|N`m&c2bC"
    b"YD<XtDkmW#F07!2%u~{M-US!RTP7fvjFqrFY|aXh!TuZ?Sq><Idq@@J-?ypQCD^_wZR6Ymbt^;AUY;W^3T!LfMna$q?_o_BvtbIo"
    b"tQ(2*<p56v%|M(K!!?<x6iH=iMuD-&p%mY&Ll96R7D_xTfis+y#q>D?hSlQDI3`=WP*XUn5Ip0PWaX9}N5lDwx>T1h*bQ{`AL<>v"
    b"))eY6udNWe<2kqNi`I<Um61AjGP}AKBV7ML91sYR(-SVJ>}a=9Z!R)A39CdCKqiOmM<9bMO?Y|8mICd?DAIcD9*tN1ks;yzv}9G3"
    b"Y*n@O5*j@hcGcUIKWfBY(Jmo!J7zA)B;};W6m62F+gI5JiK%jL%A!J8t?d^cHO?yV-hg8kMra%b)39A?oH|7|g_v>!D<sc4W{yo?"
    b"IVYCgT_J@PVham0$*k2-fQey<vS@_ec7R^TAjj}3A^w<#yxH$UxlPLfwZ=L&KqR#0Ko=iSys^W*2iqCh?s-^-tU8u^5}zRfjL3L6"
    b"*^d{=+pHzYbn6`waU-YX7izHik+XRD5d(^e(*4;Pafm%Y+Z+U<Z(V?&<H4{3=@d`3I4#bW6S_ilC^u2;0*`NO=R%The*}!lR)F1_"
    b"k=1~p2Zzb~sw_4I))>aHooqSu`qVikr-kfyxfOc2Vr6M!ACetb{dut;qJy<yAr~ksrO6{1@sPAF%OzHM92_gUzEfK~EIvLTDeS7="
    b"k#qcL<z&XCiB{yC7n0M0rO5;Y{&>nt(a&u_>0&?h3HgFK|3PN*hC|~(jCum%)DFOkGAQKQB9|z}wfAS^FcYc1682H1cj0p04C4;b"
    b"DNW%b#y~{FIY|eN8ttRaYo9w)8f$BijL2bxGS}IYFdYePcHxG$EO``V-%3ypOAuTv(G^3IN`%ZK$>?%iD~YRDK`d+FD56xCb0nRN"
    b"xH7F^90#;xCjw0A9X$@aKyEdK*k`IC1j9z1LKa>A=9o4lh}pM3#u5WLx-_FlmDCi6^aq$Amf#Co*mYK}Qsr;{mBb(jcSd7~03~Hc"
    b"=Ces?Gzxfcgk_wAFEKL7?@2z}AH(M1;6yntC4ronE#<z}#a2`hy~(tC>G7t)4xeXV7R|EXzz=|hKd2M|jlg2Z8%B^5Xp{vEog7il"
    b"B)MmEk#32N_(46$8^mB(oxJ{mgS;(l2SPdW$Soqf0Pv>^$Pt(K_#}A`amw$6Vc!EiQ_@y1FBxRSfwAh9vg36<xICy*B9R63G}*ej"
    b"SNpJ-T!@)2W4W&CvVMdzA>T6NG-kk26ci%1PgZ?N+Pq}Cp#wiEcj)tQhR6te{o1LZFZ0`*NN{ur?$eq%xwRZ~OMd(zc}Hm2Ea>&u"
    b"|M<tx;3?CR;Dt-YfmlZ(j#M?I&ymCd8Z_7A&d`R62VpRl3PV{bx!_#}MBuQRv!qL7kAjGQQIHN9Z!^GI;`U31ArrPR2Cu>g6vT@_"
    b"C9}0z7ECZIl8>lICSso{ug#c6MHOmdd|4uchLdm+O{Xf06`6A!*s2+Z>SH&H{X((H>DRV`bY&-!L^_P`*u-VqBo%g-oN6OfMqK+s"
    b"k*O#1*gUv2a~zv|dw;u#`1Z4_&$^U=TC9Qec1I;#?qI5)U$g_0MwE+jVLFt6AYx6(BW5Z3&2ceZwOexdB`M4K;Sk0`x&~69U4ybM"
    b";`Lf*_H3~0jrnHn7B_|{cP6P|&f!ADctdb#G{O9-_689YXP!LyoK3F&d$wHGjWfkn1pN|{8bV6>GXN<5vITjrODnQt?_+Ln7>q||"
    b"9&+EJ@`>XyFnX$X(d=<F++U<r_h1{YH3D5#wf-B*D4;dI6c`f5F#^_+`h>RMZfgj=CIkvY@j$2vVG#Zv6Wd2;+o@&zIZm{Xs4kB5"
    b"9~i1?ZHxnB-sdjVQXIUbu@@H<i>cO$2y48F;I8&>$0%0QTvpRGE3GOCitJa(&}HXryh_v$%6>@*+ebmhqeSVed<a#%OrdcdEd<H9"
    b"fb9t-R^(k-%?2+1PkV8;o!|FGamU;V;fz>Q3qQ!SiYs2`7iTJ~SIDs=Jx!|>LE#T@h#aDEfmmU3f^jB#(B*lk5pp&xs|XT)jrWA3"
    b"NL-Zp!~5<~k~2gsk)DICC~i3MMcuZxb(I8J$dQc};0lw@6(xuWNMn8+sd_Ihgf?<PC5dMyy3|PzhB{Us>X>O2C3~Z(UfE;T<R$7("
    b"U~5Ye(_TXG98%<hs)6GI!2&yq-yiy5F)p3A8Wm1vd(GL02#pYDMXpT&Le$!cu&5T7aivCU32>3;uGq_kxsoJ5N9l#%c%8M+q*@45"
    b"EU(0RmgEPoax(Gq2Ds7q(m;8QchUp-$h4Lvu-&OUo!&)sHZQ@a@G%H>eApJ3@*Ro8OTf_E3PT%8=tnT`FsE6#+-^~DP<1Y0J`6*#"
    b">kF&Bk~9$;PJ_CmfuY0leYgSvw&19~%aFRTj+h%8WLBV0d~`mA!w6>=sp+S>>^Gv-NYc~|5h4CINJlzTAWAV;W|BQVf}oMNEgYl)"
    b"MSS?Kjk451<tyaIg;2#bV<jt9Sp>kqaH<d1f1%~cW?@Mr03{mz3VD5Xdc~1J>ZxLv?b!8kmY)94ohZaKmzk6iMl1<A6k87=_Ze&j"
    b"w-D3L&#_LuCSyg_>3h1I6S{O5C^-@^_8L%xkqH{GCCLor|NW#Qj1qbqVoai)mnei{nRhfIHri}#(g;0OHYipSK9Nej^!ts1>1-H~"
    b"+e6xhZ8c8lt@kb4z*^?Ti=2h{bo9g#8a+?h-rH=ms&H{7krKy4eZ_aNR<b1T8;PH})n!4^U?jQfjZ_aX&2o%3lmil0q#!S-_W##2"
    b"XCl-Z`0tfifoZ~0U#vaS!(=*iTxVvJz0Dd4-A0dy=8WP`&Y0YawrZrrS}+qCnG#r%poTvRnG;CwAcvt&rqkl8y4BK%F{PPIF36Qj"
    b"@W%9Waa+;w@#T05P>9ryIvIRSkJE!3gc1JN=^=F)QnuVxi*IVF2GFPxv0htOT5uu>aJMIXsW_*h_DqO=d9#?Q3MI**tX18E=cpeh"
    b"cjhWABm>FRQPt{#1Pe~-Ig+kJ?=rqRt>}m@?2sO{Lh?zYR!0GhZMdvNDQm{&MbWyTk_3wD<uYs8G81<cDRpEp5Ll23OZcc*#l@B5"
    b"687WZiw^b7<NZiEi9E4z2I9|)U>BWW{DpdB%+7L0ihjw=aGaj0v_w+rY+SQ1_i-+!rC=~bsiRwe_QKVplFUW6cjY$Wm$Eri0I#y@"
    b"8;K4IHHf0}c9J><gO-86LU$t%I6{+@^m5{vAyE&*EjbjW?E&qkCrL>dPb&X}y$j%wLsUZcXA&6_dBE}xXb;hx{W-6}!b62!8()DI"
    b"az&BvNdJmM4i~8quZs)yLv$E*!{0k^P(-I}GhS6ntzpm=k}^DrT|(jAz|COGNDsLt0n<MFdaAquXkBnqj5LyszKkh&p;4li)rMCY"
    b"A#dG+k|o>R4!p@$xyGL4nx5l=TWgz_UHuaOE9GCl<j-N4*8${3CGi4D1X?aC5!@Zggb#CrSVAdu5DTQ27gnV0iWP=llV+=3jYQxY"
    b"4d1A*9f^rtT?z3JSi2AzMZw1iK==trQp918LNhQpu#cA<XE89xAo)&G&@=ABC$jTlHswGRMrB9{#={ST4xKP4k%s2l!M5LslfjQT"
    b"N5@w>nGU_8d}_KDcBJ8%S>mm@U<Q>ov0il#lP=9Rq;XTU5v^<bJNezYOJ21>1G>zyPkFO)E^}>dASq5*&m<OIaT$7!DoB(K!bza_"
    b"VC5E-@|_e-dh4OkvcJJ$Q<K;IqFePP*Gsh_>p)jimrsJ{RrXYK*&<sW*`w>Wi7TjFcSBH5T&oq8Si$W{lgR*4gSu+d?YC?z)>1`B"
    b"<mJnVh)9=Z*0xd0M>+~ixV&-idmBcZCvpg8kc`_aLcz`GQG;F>2c=w*{f;0$Yc?k5tz-fSaBefvs(b*33L|eu9!2{Ia(7wL8XPc)"
    b"+CfaP3!v2V9@ey=3Q=Ugfq>gryfoVa_zmr+<%*nvU~2+2#z9R9n^`SjbQp4H;Y#?q)a{6aJZDM8|90g;F^feNf*U$kowq4yV`+0F"
    b"22$+<(~9-vo81d~Mer42Z6|Q^sMU#s2vRR(lcW7khaM=?&HzA2Ad?-uFFm2{X^YMdz(Z8Xv^`1{?O4rdvau_w9>SonSdOaU8v@E;"
    b"aTZ#}Nl7%M)>68tts)`@Bvd5llF}SbZ7wXk`NMn=C})8(mrbTcqVv@tiB=tm$~YA3guZ%w*iO=VaaGPryJ^J@jIkSPgCc8RI=9F-"
    b"^GQrmhnd?d;zX?&S;f)O(DcJLz~DAf)}ocwk&g4Goz_=vZPypw-rJ={JZLUeIXfEO975Q#a-^Tg68;}8IJV}f3X^jW<J%6Y97<f+"
    b"*zYys>nEpp3@!M*CXnKYwvY61OvjLOP^n_WU01avfFnDQ-tM>=Op-z{_VzJvjc8JvuEp{mV4Ms0e7RX1Of^h*x}fNeyPJ>azHBLm"
    b"Kk}na9sRIEFEgVh9GAt*IhP)`BbTGQ>=6@mzeNaHY9loF!#o?<#^a%hj-t2Z=_*xHG6(4K)Li`8qEHmx0m_W?3Dn%rEr&&RYg-*8"
    b"p&+Pix$=b+E}fY}mRTu=Vr|9ZKBSIC`nZh<mZzdFxe<>K*OyYV$32|&64i|>RmP#JE?YKr+r|rNiN-U$AX4GvJv(cd19EZR^C<I3"
    b"XA-~cV<KY95+ArRAA~s`IH38FWK=VJx?tFh3+L2#<=vg<NJ8563Ze~t2Y?Atq|KNn`U+_gPP`*Psl^ZKX)(5bxk#oVFY{nsKy?!R"
    b"HY7OE4%XPX^aeDp_0k97P1kk?n$>z7>8Ow<K(05etTg>J)~UUaa=S3cfzYlx%|L0c$(2n=PRyk{*o-7;AT=Y><QCeE$!wNpnz&d!"
    b"4rC2#F?=t$B%CDHchK{Msy5bi*-_YyM7~{>dR#;6^S0XV*>sKr*_03YB;y1++?!}^Nmm`gf}2$G2$MwG7tBF<2#V)K0l8xzKf%d@"
    b"7ztJ#D~-W1GMyVBttccuH?@|_9N)&}v$IZHlpy9f;De;Tpv`bv;_L*KDDqs?EY$64zNp?Q81x>TIGtG`{>RQ8a8&7iaUPNl9AYsi"
    b"z=xbrp_pp!SmPq>F%5H4!@4_8AG%Qw9Pd3^_Yro}x~&e^$ek#z^vw<AasAliyn_staYb;bV<AY70O)U#y9Cs54$3IN1dr14bOGTO"
    b"xAyt7f?`;v#D5COk9S&-#NMPUzd(KqIWKOLDV!1EV^Xf1*#&CGMGkH9`tK}EU;jLY;SFp|mxQ?U?WXLuG*4cAg%+MD{46OqU-lxY"
    b"Q9+lV$iTZhcOcXsHZHb!kZt8fG~?=WvVwX^&%yG@#Mv&o0R8eD?C)#dh*G@oHPFFylaEE^o!daO3V!IgJu#!g4M*^22}3J1Ru^Gt"
    b"$8CFU6g~7|7y%^n<Cnrw@^iWzy=?8_lfVY6N?g2)VE~va+sHp8z0b2Q;+yb3x&t_DWY1AXSPC+cYyq*2s_GhYW^g>IV^sHp(+C@-"
    b"H9R3uq~URKF4Yob{Ip@;RZM9}cyFpfSzS0uG{D4NnMP(E^7q3U4@l>BaNOj~b=i)tQ7doGg$rfY7Dpd=F2F|BHiHvc?IUA!<#1i?"
    b"<L6X!O3BdCb$zoj8Avr(uxq#&KO9AX?+y?tH!5NqSDUcTMtFkkJIJ+(hUSeg1!eOFXID-{{J`aieC2Hjush{CEC9^8c1fKcr`-!F"
    b"wHL1^Qvq?TEGbgZCu`m^aTcAynI%UK5(KvDS-AkqU1zXO4yMt0_>5mLi56tbLJ9%k{e>E3X>A$QM8~FIr2mg8mOzxllSfJUxSuwf"
    b"oj1(PbD7%_sNuJ94SU-Y<2`A?&MElg7zKkXW^R2Xm~+ZE;PV<83kB=I7vcE=wz!!o<&qIX0pEZI6%Gh@I731hLSJXsQOOCJ#U)de"
    b"IY@R43}tWQPY(*RBL1nz9F;nQN=w!?F&tWMqk<=AbCo_L+_=}WHgW>q7>NOZMB}`M9#`WCq%;`bf4g7@rKltx5!ZciKbr3t3A3O^"
    b"H>VBV3<H#5OUAUPq{A{m9;yY?m2PO;MSUaU<on%>pF9PQ#1t2C)wo`6*k#q}0qkIkmTL`&I6kgkU{S*5;C=w(xE0Dugav`EjQ+M="
    b"55(4M34MHsio)1<NByIWJY@I#sEOFACEOT4Gg9)dQK))s045wG;`o9%z~{yrp^{M6$S?=g$XO|m+L42<swy`t8Tb>BIBe_*y}+Q_"
    b"OvVVLp|(mFH@f(WJa1-iFwjbKmhx;s2hR-J*w}{QxH4uKO2hEaKO{L@HLFf<g8MN%iGC#Cwq~pknvnhy5>14}=u8Jka&PcS3fo3!"
    b"F@JuRRBpTwJ7HBcsB9@VHq7($%1vbrEq#(=TtBVYr{}?sGh=W=)4{UW1Y=m$<M*c+zeX!Q2%N2VoCPQe?gjaPzaH?|Fp%TJdVwo}"
    b"G0$WO{^~>ySX1nmc~rRa4Zi^&6sI}l<_o7+{KLE!N96q8xt3mZ@l{6@kVb89$$yjm#C~b*CxldXHyqIF#}9ffJE&fUH3OXe<AS4q"
    b"TW(!~r=iBErVl?zN86}f!qra3$q|`dcF=1^ic-o|9H1mHxyx@*krcWgr`3|=W+tWFep<?5$stGc*<{u%MCMXl1e5DD_>%;<iNI2L"
    b"FuaL{yr&KqHpo1dq6Ti57o05}j2?;$kRhpsBZuY3$25r4oR8Wtt#)FI=O_brBHnisEu~xU$R!LX$sri$XY5Gpp&<F7!8Fx^0JbYs"
    b"VFer<@V$&1(sEx|%2TKL^bs|t-_<*!XpAo=LUV;L{1OkR@{;F7uhlTCGSIG0PPLJNd+1+!XCl=`+|*kO5^>gBkwGuKXWL6Eg6*#X"
    b"Vu!q-(@9G<i$dFz^ko)|wZ(qe;S|}B@r<!)l}r%DgYy*fKNGR|<BX8cImtfKswo4n;*nfpf(^#{LGNQ!r&QgN%jllr3N<l24%gV&"
    b"=20jop7+J_?G(Ejok5H`W>>XUC5NZeGIvQ5bu#4A#Ak&Nj;=TsA5v+8;#~g#>UO}QL7uyQ1Ie{WvVH%8Co<;TMJZtzPI8hLK|(qg"
    b"2LW^SI1<-KlkaqRrnk7rd@g&yrCo~SzKWBHy7&m5Tu;CRbH<GS&PDy*XfUz1{CQPxS1XiU9hlAPZ$t7NaiLn5dDAvSpZgrO<U{3i"
    b"-}@;;dN3M7okA1uA2=4%b(?yhm6|E5qY^sl-U_goKOGGatPFo*Oq&3Qqs&a`)eMS-IkEIo+92irxgwQ+=A;i=N_&J#kUo2KPP~Z>"
    b"b$vJp>^x*aQqf8zR-|es4V8^Njy)@N{_%#Zn>6Yb4~4@%q3}t&N?yOdNN(L&OE+?^lBi?dOkCm3$Ycah`G_v}1RQbWM@l*xOgESo"
    b"a~mdbavPf{9;5u$w_!G6XoPSj3JNB1V+^$)zvp{M22X}zI5FBaO9lBh__ZO$WAkVlM;V8({laM|S}J9}X|_}&hi(UoR7`#M+tg_a"
    b"4A0}VV07bbaFa1t!QAyN;pVVpdNn2v4i`#~w5G+zNJ$N%GHMXI%(NW!BuJci;sIbIL&@>}v6kK=dkaUKIPl5`3d3Ady~w(pgn@6N"
    b"u)>8`b<QaCj+fKSV}djZ*|q$LFL)h<3OLm;(w;ME?+j2!Mp(vi4L^PWQxBUm$5bsZbzaKMoPo<7iT)uGo}fV(7e+=}a9tMeQW;&U"
    b"-I>dU#lzSanM(1DNg})J!A}u}1hQQBCn~)~i14sjr>;2qG#MUJghaJ>;SocRT8&Og`n~8R{-*t9C=RIAeM!ZYs@3kX?A>zW^vsW)"
    b"tK7;5wy;hqcJIi3PqxaWk&{2x&}-aZo``2pp37L<3E%U?4{{&gAQv}?b>RnO>dbYiRX=gsgL663h@07Y-D6cwBl8twR0wMB3M|D2"
    b"uMR+!F13@zsj<P}hC~d@h&csd{H$~y6O6h^*B71tX-kr?ZO@FWX^1u%wLEww%~b|?lFLbo5MnT$PpBd|8kN4f2C)-or86Mri0R0>"
    b"c_>sxGVoCx4~to$;-hduilS&?D-uXPwmKpRKf*nV!uZK$XFvHJ(pVyyzaWtg%Lx2@Y&Uw^l(F07J)+PGfQg6y921KhT<9Y+no04)"
    b"d33rf6oU%^j7TfdDJW6NvN;HE>(EoNzg)~k0F%bSW4)DT_@-zd@36+D9tGMtNzF(Jw+@=tq^QvaLeHJXU0}%yIh2KcvY`k=xh_Q-"
    b"u<bJ`$P%-ej#=5km{cg&a#&PHdQ2}`WLq>1Aa;=1cS8kf?|dzKLOtR1z;)*Kb<Q6ilS6D4#MQyJRp<5C03C0j`O!kI+SkM86o&B$"
    b"4V=|Y`-?rL18=%ILM8m+4FSJsM<Hw>WexdYI9KRi8Ezql9|yuYQ|(6^sKGiNBZjt`VE#x`uu7?$J$J?)8<8h@IvMsyr;DnGq%u79"
    b"6JOe~`y#e=8-{v?c?)701V?97o)o@&;!BW*<*28<kc*+yHC7ISDvji@@fzG<D5gN3J_#5VRBA5JXs&4i3sQ?nL%So#$=nAx1i(;o"
    b"!fJ4v?KfQKRELCu?l722p`&SBd{u`8?xiqa#mZ<#U%cOVZL!T#H`3gT>JWGpN#f#k2i)NTuPL`B#pE*<_&lBTP$~>N@dhHz7tw0*"
    b"&Y9HD6+GHE_u(ZO^^aeli}FAcg5cm5M=9~F@?%?j7WLnc5Yxl8X}3-$a(4Cz18X7$uvv}~<TBGi2{ec`Qx85Q;Bm6cy!V`jsQZuq"
    b"mVC?_x-EP&&D9sJ{b<=J?B_c*c$i$%`y8LT(^07oJIE-2EO<7fx|Ys%AlJc%X$Et}wJ?Qbn>UeBx*S(d`mlSP>2wFx!B($-yufg)"
    b"d;b|Dy6+pF=JtZW%$3(0XTOc+{Yi)-*Ewa$nez{MoL$e8VI-Xq*^dF(b63TN!iT(A`m%ht#j%vz-p#ioL_*zSUmqJf{q99DKjpIx"
    b"PS6Zhd|T^y1J_#C7Ms58GWVSrsnk1|%ryuJxDhF?Qw)&`K6-df)yqL#J`VpVfcS<P4?np${=FtfEeG&IPTY0Z$+xRu>yk&05h~7)"
    b"V-v`?V0w!u;#qo&1k5H<`DRp#sa-1ixjKmjdbIIpesm@Op^E{QybI2WhE)S5mg-Dbqc&_Fi>DdA{^<f0-NDMlcPXauAnWHoPw{^$"
    b"1oQ^wctlF|O(haWWE|utoHiPKc|z+`kA7C;S@08WCledZgt;7H)@wX`Ve|n9?TtBJg3PJ-xJZ96fr1Nld<)&-%n(;s>uRkJ&HcY{"
    b"y43i@+fQ5%w6u+s?M1`<z1QVkEGZ(0pjEtR{kU{j3BCO7BDu44!vy!|!MB%2;gN@DzC|dNtvZ0L(be<=TgWiR1!I5m6-MDRq;mi`"
    b"{VxwVBpeUc!TC_3?Z)+CLejQq3g6AERf|6A#m)_&lp;dBkfWod<ZtN6=S+AD|4}2ciGl7Y&*aFHa3hmZ*?0go^>lRHi+iH#F<8)7"
    b"ei>g}t~H>}8uTT^^1`sAYlJH^!qr5>x@dw3QBVI}N1lNnxRk+=N@|YXMKPWepWIQ0+Z9wf2#trZadX)Q5I9N*fzkopm_Rp&g>l|y"
    b"7d*k*9b(j(dZ$S!l#eafwaZetML7QC;WNkJi|E>^_87v03nYs9zLzg7(qG_auuPCoR+;hl%$^~AETM(_sUPR@egC4>V9K!UYnW6G"
    b"Xo^cdq8PnXcY+dL-M!&_{#cD%@r62b%O3(*ebksqTrJ77i?lk|#C88s{ZLg8-iQo^k-3DfWi5cNk5ss@Wgt@AyAymY_tj7)Y_eVk"
    b"L@C1V?-#x_TuAAQ7Ke+7`!KtkCG-2_`X>1@y}O%UKYUHz-`wF3$?e_EA9vG_Y4UKxKhOU4FuQ(8ZfAEN=MN9FcgfqYW_o*jHNTv`"
    b"y_zLg(=YgP(!VZew-3pe53}p!2Frh$-_Mf!hbdl|UngJg<`47hKX}2*o7=B<^FKa3m=8Bs?`C)Wg{oJyJHMFRPVXM(vwOhtdH!w|"
    b"!<0;>_XPGN`7(d_aP#TG18;8L(;{D!f6lMprO9m03(fv@dpEnkCje;e`A33yMt_`NUtWEBN3f*HTUz1z<{`P7)5++uhnv)3H+|Nv"
    b"4q#~gkF&eW5A@^o?fhy^_`+wk-p?PdX$!{PR3N|nbTz#*x1a8AZ|-LoiJ*`cA%x$}@Bf+52^6va@oDN8BJ9!{AE(!sGwc<e+0ZrN"
    b"xXIU>Pf!tb?yGkLqySN~<lXH3?DAp$d6wcy+UEY#$C={${(%-X)2plGdUi?hPVc@Z_p`gt^Gn9V-RyQczXO&oZ|?4}%FVTq(a#rB"
    b"T<#MdSFUPVB*rx;X!aTO@#*>sn7Et$$0s@~s3aLu3D%$faW`W`M>Ju+%n2~uo+pe%2qWcJ=nsJ~z7mPuBp+|y&EMl%lyEL@u0PMd"
    b"-kTUJgy%rA)3-N3%v%Cv&hQWfz!L85-Sp%1kJ)`h8Q9b4N4C@C{&sdb$3N)rM2|!OSAweRdpawwmVTj&BvZO$tN`Mado-Vj5kP>~"
    b"j&Nvi{4NIeEbM(ql*!f2Jt)w;n?6hvhM4~M?F>)f&8`Vi%wyBb%TIU2Z+HT45H$Cnhy&->avL}=v-te(opDUYbo+ifzxs4HCOqtX"
    b"Lny?OOn}i%$P@SHslnwZ^Y^sX<p;gCWWdT_lMi$iZ)fz_^xfw<v!m`qK+Y8>bUI!^@hH^y%Y}Sf1fRt46nKBoq!KHyd?56EM+_b;"
    b"2ZS8T@BNSusk9AW^b^CUtTF6Bnpb49u+}%L6qa@=DG@d>3GGe-pgl&oi2pAJs;-pnT(bzKa+bApf}*kIJAWggHHc{~+PXylJP%G5"
    b"^8+?|@l=!%>_=iIkqs6KNe8__p|N0yh|umV8PJ3BvxGldOxk`t*7eALM3;QeC%!-!{`(-`b(%7Yq@3%)m6m^n%DX0GRRL(D43d7="
    b"hkb!v_$sk0XV6bhYlcM6@yLCSEotsr^Dlin>Mcz*Gtzc4!w7|YYmTV<GEmKn6`dJ=I$O*k{@f-)qw+n8;fHwLmsNd!sf|m{AGAg+"
    b"MNxI8!N6d?y4ERg`Ma9HIme;fY=xr%V*mEWJxmsrbX#x{QB-Cx-)m_HU&J(Qe`z!`nrb*4O3W+q68d>iw!Pi-H+Fv}%kVA8QaogQ"
    b"KX6;KQz!8SH$7+7``NDiDO=d4N?gAIo&3I=@fMx`Ma%6(y7Zzc><Sr_%nv8h0Qtr5I+e&-S!b8$$#0lW_dD&tOVqA??|0evLBH4P"
    b"$~Feq{j2}p_~4R@Zur4v?Hf9tQGC`)&f0;0p$$K$ZTQr=F$bZAP)8x{M`y!!)AK{m=HfU4!a4o7tJX*_xF#L;#>KLy>y)Xq@JF4w"
    b"1`Xm&wl}`7785jNxTXd_gRqjetFh%p$US9vCBg8zx7N2fKIezK6o$CTZfX?r5iwo+%I0BZ-RXsOu3R*WEZ|byK_YfkKG@{9b=Pfw"
    b"ef4U$+g&_X{YBk8zH;RruYM<hrYPM*(@i|u1Vcnbc5?h%K0VGe?-A!~>Ize%@U4(+i^>%`TdXLzu^*~c)@2-QNu88)A6v<QkES!q"
    b"qx>0HJ`{HYV=!#Ta~oyYX*{qOgKM;9^*7!3_rJ`E2XrW-nHi_kxA!+!pB`pcUt>?^4d1C=XVUG7K>w4!_`Z8_5tbYCb5I>D%Wa8$"
    b"BrrK(Z(c#T**8V|NWz<VyXA`*5JEm8OY8j>;YLmuhOZDh_!tKNw$h*bT7BH<JRAsnBHo!KH!C(od}2GuOt-b!@D*T^h4X9QsCNJ3"
    b"(>zQ+*3URFKt0DAk_j11L>G(t`^48xD#%=Gic(A7)e>LVdsH-NygGaZ!F|!sHs@T^1^<==hkS00vtF2hBon|Kxda<;64Lm7tUD&G"
    b"_-}r^_c`?;<H(ntqt8l;g@#|KSM8Y_U*0ArHGj&a5;=TE()f^%RJz5(!bnKO_al?TqVH0>KeSP=L?o9p6o@r7@|adX>$TTrI~n`S"
    b"eVyP@Muv!It}GHr5XhE3?y#e#iaHHL>Nj(AaTm`LKH9ljgq@Zb;M3i%ZUqRrLK#?dD!PX%A)Dn#vNaf~!yPxM9_Dr|l+YZ#itV}}"
    b"Q@Y-+_pf&A{Yygg%kptsUaY%KNw@RAP)h>@6aWAK2mk;8Apirb5#?qP003<|0015U004Alb98erZ*y~FF)}hQV{dJ6VRB_(VsBw`"
    b"WG--d)jMl%<3^I-^(%ULz#f^UHInn#oHIHgnaO5zx0xA?X9qY4T7n{55^wlgHYHmb_`hF0x|>aklI>i8!%YyIWOr9rRoA=Ap69))"
    b"iaKtjh)ePI_V$&SPrnsOT(^7pc9*p~(e9*BZM@E<sH>*Us!~)N`Z}LpUyG!=QdzOjV;q@!o;R6f1x^%kvjxaXPBu+dh;^o9(h5Ds"
    b"Z&5Bct(l&vgL&M=YL{ng^ZMVaD$R2dw>t({!xKz05Z~DWK(@_Pn<dJO6*A4@ax%I7`IqSS=bzqu|F>JQ5TCvFP)9rEg@T?A^aLo!"
    b"c`kE3U|$ELsq`KuKfL|^{p%jYX1i8VqK;)^pr&yfC;2Dy+TU&>hX1^_NC84#CA<XR^cs9TbdQ9=hhJXbMz7w!`SAYj-w=V>dOn}="
    b"f3r}`)-(MwpVM1!Y;MOMCX-1jHzJiumC7hi+Uy{syQ)cj{1My`p4mo}RV!xV<wD?R@lwoZ*I$XM;n%DbE;=`sxF&|v79Zn$FMn*B"
    b"s`0&_%R`)JDb2TwK>~SaamZ3x!KYR>FwYAJQrpC(%23Lb&<OldTz~zw!A*bpdVbyQ?5_F8!p^?0nrNN12*>YD>A$`N0)xQWrIDZ("
    b"Ww*TB_4?~?gv^0TJN6Iw_Lb&qBjYq`<VH5KOk|X2rSwsJHDep8_IZoP_dxHYb~rw*YFYZFyu%d>4~`zzS7}ym7v8?zTz%^WB32;q"
    b"utDMQ8@7`Tzyp<<zRr^NJ$>+bUSQ{C8$ETp$z-0EaUqrX!$K^*dz7*x{s4i-U+Ii~&gtj1x4P*`?&$&ly_EMgXt+#;rJGMXsq%eM"
    b"Dz8Ih0|L}kcPIjkP9OMvD2|~3JVNnB9+#3%4P?WIHA}>K6%Yt~>|i(~1wC*;w2vSIo{OBnIZ?w?f?n_IJWJwMI`q`pz0AEncvhhl"
    b"a8&!kKc`SATK>1<3z0GIS!lIDmit0Bu#r#11}E49C-9K;Mo++f<Gt@60WAd~5^1L5Z6krDTIATciT6MKAmUbhzJCZmA0Gx3GS8OC"
    b"!xfO(0%HuWu9EOHtpEu-nF#G3Nxx-c2*$oi?_e+lGu_5$F11<^PG*!<!E4szBA;eksZfQq>wx3WWyD{#+=Jw*T?~rq1=F3p*JFV("
    b"9~uI1)}XN@Gp&7Lq}Q%4nY9n#6hC}?_vhK{ns{jZXtI;ZCy)o&WCL_7L4FFYgxSm3xGIOU$AcQ80jD0>(I{7IZ)GrVkG1se7|69E"
    b"I}Iv=rrDb84)#m3gck|XL?pYoEI}Z;wZ$How5D(Y?eiAw3=uPfIS3U9nXn#cvqwszTyuy2_$yGkT-k3=H+v9qY{%u`Ip*&PCa}RD"
    b"Tl}#e+Prbb{b;P-eb|KCa824x5ma1&o}^YhkhFnfJz@uGL(qMra>fLHl1FU;;RzS}J+ub~L=$Zm1DUWG2+o1yd?*1*O<W#*D>(-w"
    b"P)iMM#2*mP?K(Kc^0LooPJl@OgO`<PQAtWmI970+mO*GTs#2D%cS-;wI*n_Plhj8f9N$OQhi9-T-o<4bVra3CbKssUmDUUeVeh-K"
    b"I)NMbARNRMS%uG*ZwxxPq)@-eSb-%-fw4W0=tzTN-P*+v0BMPl9kce95fUMi>aZNdYvsq{N~~E3;!v#dXnxIVzYfJe1OAMU=CjL?"
    b"VC5R^&)&e?-Dtar#*<J{@Cj*VECLKhdsgYDvlad5)+^%sh*ps;<GD-t=xZaxcp8hNQT;;ivl;@Ead`?2U9N@pg7Ew;z%`{&wQm(f"
    b"qMhA^J#Y&|x~?*mfPZ&PBe5AjlN)Ey4+96Nj>Wpl|3CRajq$VHppERG?F0dlZhKNlh@ETMQdI7(5WV@O?O$gNW}1WnWfE762OU8M"
    b"xg<#YKld<6iTOQS3gK*^waggu#c1^284j9ljf)$>_mAy2xwGFhl7DUp@3^vKn9jm<9;Vl9VmM2)NBrzy{&$b#ng7p=;|pVwiH@;Y"
    b"o}r$PbhTfwqQb0!B~$Rk$|wI|2KA@k;v*2fp@RUiE?b}@H;2)=Q*#=4G7;+<!a;VkGWEaBCg#}ciWA>Z@bOr_PP0}PJ><z1cEl~s"
    b"QYV-j?*1pvh+<^Q`ovSwj-htdAl)G9ix16SI?>B1@&FR!l#wJW4!RVnH?R&yqZKiX!=8cL6I`dpfP)L|K(+fFxE@1Z8?j>DoG>zU"
    b"Cs~Lm%rTB9ufTZ815D-^94N@PWt<~HS(#RM`czdLH$+}lV|9gwdI<(i7$z5bq^i$m9kfimB*2%1|CKE{;?6ATNmaIShKWW3#z0}l"
    b"T4zb6;8;OJ)({g})58>^0cP?b7+BFk@+%&trkf3P9+RiMnooYO%;SG=s@tpp8KD9n<BCr?P?kSxtT*0gME~KYGe#O($e==o^JF`X"
    b"tAQ4qCK%jSef`ngT?m?_v0nA2(8ew(P0@)pr!8Od$xxJy>sX|OKMTd25)-|n{?5n#q#B53&}YqjJm9F@7r?SiCnf-WUxKztw81jn"
    b"4)ZfDGl=I9cP-@$LquQN%|C>RGRjylnUvL7dd4%+4=}(5e_3A5SIgPzi5b@=np5irHA8V9prWX~(R`8o93f?o<_|7X^D{`%43nt&"
    b"xJk&%`^J+wqD@x4&y`d@Ee*AQi)ayq$61*b`$8M79Oy!;V9N-1S=#QLvVvY5<GH<oY|{EV2NRMb-0Q~GQ7yKM-u^ek@W28;5eki("
    b"Asxp%#>yOa=$32Ki3s+0U~*g-kmuQT!C7o9skLmfDkX-jap|dVV>Cm9?{a>#3T$PGiUJHG0IAl@w>dCj=L}r1?;GzgXs*R)7vzJ*"
    b"FE&FO=7Sc3??fp<89(a{OexYN`Mf&Re6q#%WZyJEOSFr4hTV`61gAxj(?Z`1*<l*}7xC)$zuvqOMSQdlNbRbo1>+8B16Yb*$q^BL"
    b"$O?+bicFz@(hy*J_A9Q<wbB5LgKRipTSGkY2}MKvUC9nx3i0fnhnf!0j~_Wu<HyW$0M81`0D9ockQk6j(&WAn^VzwR{kLx}-`1%8"
    b"W|JiuD5-<6L#4q3a;x`0{cy`H>>t*U*L+xbQx?^buu7xvb(KSw)@ITim$MDlJWvVFY4Flqv8{S4+=1*SFemJxJPq>UF~|oCnP_q>"
    b"kpb+Af@5&XRNlj6=UUY7=nh5Sd;kUzTj@nF=`6d+gL+&kAp<491v=zRTk`5FNTvDdPh!3bv4ptD<6@o0VyA9MsI=MH4X+}Y!hvzp"
    b"+XX#2qlqYHUp`WEW|$^3D_Gogs^0Dz2@7tqY=EKOx`~rd5+j}UQT+9GT-bPLEo;@jt@mwINDSe@zmU&y1unEXp%J}M>>@HQm^^8>"
    b"#Ln9aQaCDJA*d8%bO^=a5{$zr4F38hgQy`H%uqb&;@9H>iOv=2($QW^do&*ijR1A}b!Kaf4G8MPDG?`Qh7<&NV7Q0J;T|r)?U5IS"
    b"kf}WmFO|4v-l3xp5`+FpcYTfrpzS^etT#p$c0p)Iaf|*SZ|`Jdd<tWL4hGO+1khm|5T)-3EZQ^>@WcED-Jx$mf_1ido?xNaLPl6H"
    b"gCpS$UCVhQ$u0;j_M=Q85kY#oNhc&ZVl)Ewa1QLj0ed(D_HY*LBMjpWI;JrlBXB^lPPaDFrsqF&RYz8;&Pq`yM<}9G)pZ&@2I|`%"
    b"F~Uj(T5bgyh3B@4u$X^&-L34JLdF+&JtL=UwVF)#b&9vjgq|Y|i;;MVun)p>r4k2M2aaJb55VbnSe?%5#)5(2CS?0nbH8gag3z^!"
    b"n>5nFf~gam&s?ll3k-nGH^7$OyDk>rscu*MCXrlJ_DsRn!?4aNK_}~|k%vs#^0POee(UwP(_2tfsR0=u=ANmCbQ9tPoElfmqAc}R"
    b"Q>-f0elP^tUzL?GZI52DTM;}~haanY<J~RQ4>uWj5Zm?j{l~ejS(~c8b*t1zwV+n4Db|#f@0<!KqL)<gKE-h_m{Q5SmG`ZG(y(Gf"
    b"1BN->%GUQN?Bxu`3k>Bv0r(#)jJpP3fwOqGkwGjIvE<_nGdehe$GD_P!BgbI6J7v8avTe_PZFurW}g#(ntdrYS)<yqy9yX6ka<y3"
    b"@9jki;$X0{6P|jDLK4h4?Ui#aXu3=cKnM}4Ef~rUtDZi%876YcD#m!~sq=mJfLKqWCRT7z2K}Hf_M>xp^pDSY>>`3XDXbVPBgY*#"
    b"k}5}{;)WAR2G6misfA;K&#@f;CpT%&y+V8T#aUe!fb#~_vvo`yMCNGRyK7pQX3B4ScyBPpZI2@>kyVj1#VG)45y5WEX{I)io`Y)v"
    b"z*c$tBMuOnftbF8B!)_E9SZR2B2(;DtFDY;7V54y%_+PqHWid|8*@t`!ZFq2&RzHVY}`_h>iTQ&j)4l@j+f`Ai+;^}Fx;<QP6ihY"
    b"U9ZMT$LO#lb)*OMvfaN0U@nb@EqS%g66X56Gwk}_Q*>&YwcmU*{}O!OHX}tvW14%bvCCM;m>W326k}(cuRTpTg>#9VcY_;REVh7n"
    b"C7{u=y_2#eOYrjtL|Pc61tHCXvg@Uk)+EqHLx+|&bk?awJcBFp)`C$Zv@@jjK{rS*E=+XwMo-te!f(sjiaKj)1-+Q(`AXlU;H>#Y"
    b"UcKtvy(X|a$R>|#MQkws;$M~Su~iUunUZe;%*rrE1Tx%fqrRVK`<bW%aK-7Tw%17niv3m}OfPWjbxwzlXqW(GgvD7Abt&H<nYXxy"
    b"kKga5S<+6?hSHU+|J*Kch-_!U6Sgtg#Nsb81nUl8&Qn3d;}r?ManwzM5c4QU*7$>#Fo#WNLw;w@@+4zkJu~j--IpF-k3^$WE`c1&"
    b"5qc0ci|PSH5XH_SSfAukaY&ZfuYtUgX>=fH9vWLCWt{@`7;$zjUH)sF>?HgvgFPbhM{zy->dzKr?}#4(ig#j8_;_}z?y2OKTGh3g"
    b"Xh#y7_*JHS(b-AB$<4hj94!WzqRZ;?O}7s<zW1-i7p|iXsW50a4PX>K`U^3SX0sXoAK+;K$SKgHF#7U6Jhp)ARkJSAl6f1G5!Ps3"
    b"b+k<S9mm?M;$K-1=9JI#D!MT>Mha^q1_WM~;|_QkkH62Wt>-p*buDbdL*%ov*8_&c6S$z)SNmYwE|k8584bi~fY>nB6y}PiV|7VS"
    b"`aMY62KV51mXzRVA5TrAeSCE6e~OFk&_0I<_9CCh1BS<OcuJE*FDbsckS`DW^%4l@VF3p|=<>;;=m_yU?x6YWi;pi}|H!d(tP`l_"
    b"JMh0izf4dE;`~KTHDy8f!7NNCeTSqiSdU_%M6baCHiaZ89eK_d-6xW>>fgH4`Y8vdelY9=(ZMJkyxR++w4cJZ$F3z4-mv2X&Nqs%"
    b"r67v%dcunUD?lOA2{8RR7WOEZKh2tc-)yO(@Qy}6s#VftHB!EaqO?k)C~#Iz<1~$8y~K@`;QTQ{Uc93Ylby`#1%)Cx73eW>?){k<"
    b"96Gk>Rn5`60Nx20#^Ar(9TnZ(m^|s#?Z->tinz=+AZky7Wn@qM$L-rUm!Mu<5t>(cPFH+RBk<o6OS^6@Olfty^RQ3yNt+$&EB?cr"
    b"^E;W=V%`QftkE~<e&XI<umN?4@s{)pH&wp*!>i-Xz!qbhi>}S##Hm}LqYu4c&nX(wpg9SrOcY#-s2qr$I`lTu3Sn9|6Ir*ye|t+o"
    b"ap(ldq4-aE)K4FPb@WIj09fSwbpmsOdU!G4_hB?JcQNR+iK290)Yw9f3<>Eru51_ALC|vp`mbe1)OqC?XEST4*!nIpR*F2fZ|Aut"
    b"XGJE@=N+Bwi+a}a<MO1fY&C51AP9)dU_E?VUg(Ejnd&ViBDY7#yow+1v(}%XtI>Fqf4L4O{{v7<0|XQR000O8001EXtXj0NbOHbX"
    b"ECc`mCjbBdbY*jNb1!dmb7L_wGB0RkY+rSBX>4C;WNm3LOi4pUPE$oKO-WQ;QcI88Fc7}`SByCAO40UlYi}koi`Bg3n57&;Vu-5{"
    b"Bij`1zwb<7ciT!xk!R+6%}_`Ux$Vpp3}dM~zj}KdB0O}D@b&YTZ_u<SV?5LsZyBqNKiLqho4^Jbj5qsNIQn*qrcdDDjRALnZfO0{"
    b"BoH06(<_{f4+wDk*xJcXM`)o#9fp%}K$_qV@!EQW!#%VixX!l72fgbqCo{!1lHS3NCcr}+3@n;EV(~bO^rjt|oq&38Ex6h^xJv|Y"
    b"LiDyHjs)z~jhCK0ytPMrvUdf7&*1|@(o4Vu<THVj>+ONQW{!2f>_;1h1bR!<`%A=PpyIs6gmQdx9)cN1h71;c&sjg*%`;^EObd<o"
    b"6$PqX2Y326i4E*<@e@j#8Phvl*{t}>bdf4FesJUHt`x0vQ*S9z_|BNdR=an<&79?S+sQ?=db2<WIDcIA-U>rIj<7fPg`qC4xBV-Q"
    b"C;1TZ@U|V{?EI|vf6OP;UkhlemELkCKsHdT>P2QEg9UH!y+~jy^}5<<zzM}my@P56yxhSLS!M}{pS2QA1C?U3sB<Z>Cd)M6WU_pQ"
    b"CF05o|G=`48cB5pBzUKiq9L+EsC11_zLdGtyM(QzE{SthDd13ZrDeLwxq^D5>Z%bapCN52%auYEQHWAMp(@ruyx;?xHP3UBVtj+{"
    b"75Rg-s&`60uQjZzJQG-43UtPoxwuJTs5IxYNFd_{e-<;ULKekn?B))(Ye6N_<M>OptV)WJR;5<>OfaR=@6fGmL;_sNh8D6?Rgo}S"
    b"CnBnu1aYOfvCyjFpNrrKy*G_`CxlG!9Jv|-Q^dF7C-w(WO9KQH000080000X0MG(7Qy~Qa04x&#04o3h0CZ(@baO9nb8}-cGBPh{"
    b"WNcq`bZKl~Xk=|^FLZ5Wb6;a<VQy|^Y%X(ly;$3B<2Dd|*H=tYU}GbWt??yJ?Ko|Bv)$$)L4g!~2~tCrXosjQIhK@du-kllhooeQ"
    b"q@-l~P#K9y@yzhdMVyfb1Gw7mLbhd5>ZLr6AYQ|-m)BQtyJJ2)VSntwE%W8lq(7d)$H<QZ9&LJ++e7-`4F2E&i{Vq|?E`r4MS%_("
    b"^+z+f^imJ5l8{y_z@+aC2JrqFZoMsId-yHeb9hM8T{0UCHavaER((I-4idTSINLbLLI&wJNS6MC7ey>|zVA3d7wP%^`tlY&sM`=_"
    b"+ZEgQ4{Hx>&%mR<I0~O(1iLs%_==SInm__PQhpE~n1R~^?7>j!*?D^+k`hrKrSRbf7T`KvM-kxBE=wVdH{1t5{A;=6f3vV>E!|CL"
    b"?mavSk1YdoN)2Kp5Mph~rNf$VC~$rprTaK+!VCq5+{Sv+4c9b+goP9y=(xl`7bh!eB3Y5O#Sk_kQa$q40u+@Vj1ObA+Le38Sz6ij"
    b"2eGLL5@FFjS|PgXL*AM@BILJ>RkMpeC^LbD@n=#G9t3<ZNOCJlf8m>q!Z<mZ_8?0rAt8Mrn<y~w<n6g9Vj9tma?4SC626I80C!_S"
    b"%kzC=H91NGcU}PQ&cw>&ayxgb7CbJ=Ed7>>n|cuDj+Y44+D+1(i#gS3-r(iDj?E3yuI{vc&CS=m@U!<!2_J7)&Wde#BwbD_i#W;P"
    b"-;v01b&ke-Xv{~(d~D1o#{ATnPw(fFi0>t=LsS(3F~DLlEC!=uFfIm@VsKgvruQnB#5F!zxpd762bCey5ojXNK%k{#Xd)~fBOQS@"
    b"kFklcbW99{&EwQWSURQ}0&DznRw4qn_OdW-@ED5%5hj&5uBHM`$}A*U(?hfLf`F2m4nDRK2Oy2>^OCQjBXaYCNC#v1`c+LA3pIcD"
    b"&d6C>z@xzJs^FJ;#Fb~2k>;h*>v-Sc;uM|(hjW<H*YR<gMTH7Z8HV@r(WJ>ey!=^Js8;9Nre^|;6qbYg)OVQs@PDECW|pY46cLce"
    b"T%H1X4DzTiiUg?jxR6z<OMW^+TzNjw?uFWu^0?B?qO*`-UtW~b9#p?YDg37tDEMohewBcGAb{UQ;H8DZEAbXik{-Uu9ZX4GIO5{q"
    b"Ug>s$I=4~hMiA<)JdhVLZfCALrDJ)eOX-sb7JgLcAj}l6?th9vm7CidR+E~UF<lyVUf#@2e9LnxKYrG0_^CtP91AwAY`nU%(4Q}4"
    b"?*rd0V008<uH7Z=V)eLkuGRD;L#^@`eb%A&*B*XZ#2+)JN@BG$E2BIVHD_k1v-+gDhQ|iHo5K+`JT~cf>-A%kel+wKRYbbK#$zMR"
    b"W7H@6<8Sbn+3{N40EMlpvqDl-PuFe^ngm2Sb~Uf%y+Y#-Lcrbuu~mR1tWKg{z&%J<jYXq?G}_t$8+XVhEP<9C&~_`f#Ub~sDbT)y"
    b"X*9a6Hq=pSi-WY<5Wv=4vb}`ZnoD-zuq6()$%pug4R3q~<qLVu8;g8ZTdwHQnmZd7vAvhFL$4rSWT`n3^-2wg<)f#);*?q%Vy@MU"
    b"c2PGM6n2p<2U2x5jf|5;o)m8|3ENCEl+@5_vdEUK9`$lJaXL`7(Q`_xh_hNDJO~we^|}xiJC(U*2$^|g`upeIE_}{^7NDMAl+1p9"
    b"VAs~x$^kBN5jsMmbTE}#szCDn|9oK;&I$@kl>TB}!3<4IHSQJMsKn`or-B)m7%PRWXN&%+pPQV20Z>Z=1QY-O00;m803iT8ZvFka"
    b"1ONbb4gdfl0001VWpi|MFK=^mV=*!^FKJ?Bcwb^~Z**U9a&KZ~E@N<TtyXPsA~z8J&ad!MDF+wAEs#VJ0V-8(PmxmT)T^qK?oKP?"
    b"^@7E&mwLTPDB{0&Y_D0{3(1%AAz9Cx=jEC4eEf*MeE#+8)gvR6m-Ol(p<J?*Q87iIK0jVfhS60at}-mC=={Vu$*P2+?%!-lUt-23"
    b"T?s5%!H4T^$Ke-cNk-#woYTAzJD)jAODQPM7Y>Pmc`OUz(kjU^CU=WY2kt>RX1u39uvn1+B5N!@d{Bp{KH7H>{8);5iizIM(WH+A"
    b"m6hOVe6N|MOr}#--;B}>m+LrX8C4oj-$p+MwM0=)r%T4M*!7L#A36dAf$aB2#MoF?X>7foDQ_0N#%h0n_J_ma{^%E|4>fyOvVUo>"
    b"uY5G(>g+nJRa)sqNhOUn_!usWLdG~rM9k0}9Z$3@8yQi`m@BqAY>U`C^CSmp3TkAdZA6VC6aU0zk;-Q*XlxY}QL>y0k3wG{0UT!@"
    b"F~x9`OW=8UMUuz(31<b5%lKJ97Hesj4mnN&t>sG4)fvrzS8JbQku}?vG^0fN=9g6o8HeJ=@U^Rz8=?SxmbA$Umbh(5QA0bL)-t21"
    b"&rpr+NseN)X#SmPA&~A2lV$ifLwEP+@{-xku%403R$Ct_+}NvO9*T_GB8RuJHLCGjfjg6NEK$l7FQt;K8;3~&sWbhCg}}R+{@h|F"
    b"W>#@<G_e?<+XXV%1H@L_eG}6@dKpJibUi?Khk-rafx^wr<ffsJBPGxrMWO8Ix}^=2YZJO{Xw|Y1oAF7bunekE@sh1LO%U0UjGBy_"
    b"&l#FT>Zj_XDd%hCk;7V<975}7$YwVHCUn3_ai=vLl${ZFd(1&A5JT}}$?HiJDk<_=of^>oE$VMe!zMPz<tEfvI!;NL*-c{Y7&fW8"
    b"xIph5VD<x)`g!#IZal%2ERYtdh@Q~%x)49Bw_>O=+G|_tqp4fjz?^D!IH`o|DmkX=tPXVGC#<OGOtBz351BK!dF=B8LMDUIvo~<^"
    b"Z0Y<pI^SG#Ka`5@*BozXteUp*O;w@a5Av>lmzS;$-}3{a8HDTwaKsSw0W{%gL=@GaWR7m%cHfJ_w&?ssCQf;)!z=8rAaL$%3gh#e"
    b"g8Q>dLw$EoQ1zCJEj;rvf%kD{imsQKg<cLoVW{E*j|RvRY8U?p^BZ0~bN>QEI(vl<k`$Fhvl;3>{PNq^_|Lx{6)wpd`tQ@1-yZ<F"
    b"d5(DkHG+wz%QU}5I0aWsrojjnvU{#N@Kd(UWGv@hb*iVNBC8-v*sd%~Ic?5{?{w`vdU@j(9nPA*sBgF3;rRYLe}5vyW+StiR*>_?"
    b"gui#8OGv_91RWbeZ%$rE_$kb(;7l>SZmRn|u;-opSG&auACC6Ab6iPuWUorrbJ`hur^WqM$A4W~a^CV2ye(~`wF`DsHlhbau&PYY"
    b"SuaGz6%b=8L?JGa{ugH703BEg3tD3Myv7oSWCP9?Hjk(avDF^=omY^5d>NtO)|y3>7SQR?kz2O<e$C`^2MUzqC3sz{=uvqR=rzc%"
    b"oh&-5o|l<s1V9gNw=e=QOqi@78?>yF6@`U?!tO)s$*`tmvn^mOedk?cy}s+_zH{jO2T)4`1QY-O00;m803iUaFxroG0RRBx0ssIY"
    b"0001VWpi|MFK=^mV=*!^FKJ|KWnW}vVs&R<W@%<`E^~HuQe8^}F%W#eUooiEEA;y1n<6OIYC*72K|$n5FMHQunjHC13jTO=7fUPF"
    b"ykyzQ%<gP<Fu-CydC49`LCR7#<D{G@1(|c)%^$L}{xH)flgyDx1_L~;2urOUYNMBgm6qJXg(Rn?uPQPSTv8v`Y6IpRt!oFT;VnTp"
    b"i|K6o2%$ch6g)^qs`09ytTp$NP>NFLA7dP+3BswFVQX@Yta5msO`h&?iL-I<06Mvyx9B+OBC>_5y@S-1C{W1vT=Zb9%T>5TZ5K*X"
    b"lPjgSs}Qst?cI)4dMR_=Lt|sp1Wc~;ZL*2Cz@KujZLitreE5dolx^kr-_-w={X;%bpw@LRlI}$dFl$Ane%cKq7@aPMzmT6kBQ*L2"
    b"?JON4?wLG9j@<?1bW4+;Y-4ei*4h%UD9*jxVy%S|Y5W6pI!NOP@bwk_baxM%b5aI*nT~omnl$Sb*M}7a*&q(?jZjs)LXV5Z&E8%f"
    b"g}IR8ai@}RP)h>@6aWAK2mk;8Apo1j*&{#~006E}000^Q004Alb98erZ*y~FF)}hQY-x67Uu|V>buMsuy*%4;+emir{EA+<HU*3+"
    b"4nb1Xr3|NRi=I`jEGd@OQ`xbL1p-YHBM{)=B1-F3)x7R|s#5uZB+d`yJ^GXRlAP1s0J?!DM9)s*vMm7Jea`9b)92nY4C5@grNj@?"
    b"b?Dv`H}XkBS8+y(7e`qVhxjw1UPgVA#Uxu&l4h}YLr!P(4%+t8V3mh%7AHN!Fgl%JwT_dF{Fug3XP(3>@>5Q8O2p^MYMtG8$rZeY"
    b"^q;VWcgmItb^Rb(lpSwrly%89`!4zfs}jyCj^Zqi0<Y7#x;#BUpS&jyG4?)w{Oh+y=WKE^z5LVJ)darvd&2?yaB)7pK7GeO+57C%"
    b">B-ro`ZySMu1>!@e|0v!xV%2SIKP6grtvzYxzQ!Y2byGt)%kFGGP#&uzn{Fiem6P4=6$XcH^?5pV7J#vj@>TbPd=PZzMua2;^H0l"
    b"`E0z(v)DK$Bj{s4{wq8U@Tt4co`(;ePRFNnvZUd9x^j~nnwV=hVN2lC)JuYO7Q~Tt+#&EstU-1YL>Wzpo5CY&;L9XF7rmg3HFB^("
    b"41DRGxicD;C^CANImSQ21Ty!A&SNi6o$Dm0U9xt4+!e<J!fmTdygW(c#4(n@Cj*#h1-Q3%y&E$PeCik>ooAwPO(V9g4w>b%SxDjG"
    b"JdP+Q38$Pc<BcgMhJT_s3S-X=i;-P1u<TGlWPpm#!Mwl_qyQvitrb}Olh7<rqViKo5Uj^_4E%TtOTs5()jIVyLALZ07bvZ_#J4m_"
    b"VAcusg9MI=i3`{0<z`tD%<_z;rm>gB>s6d)u-t0ja$oo$u`km8cgc@=ng#QFvBX`nNn9X2T4YOSaL{M_b?4ap;odpuD)Z+AEga+7"
    b"pg$ZAW-xw^Z}a|qOnrDuXc*ABW2A8y;QK62U}BrV2k^GVcepXNeC@j#od$kLGdI0Sr5;Emtgm2@O%ToFX%ffTozw>wL)Ycrw8(Sy"
    b"^O6ROWyZdb%i$~cZhF^cKkn;rVBIK<82P5v)wLBMn-t%fu!yT5GVu$Ce@FHzc3^bUp9FAd8C#aji#V<4jqc?XUUG_6{w$V)<JPUn"
    b"-gbycL49i$G+xmxxi{y=^UpYuhv%OG$%E18>C*tjJa87QMRhd2CH3==n$wo^DNnjMns5T~^f6^p9m?i`td6pntvd(FWe)o=f0PRn"
    b"ElW6Jt#mZxgi4QIBFJc`o*Q{66!{=)3#DHxbjk%zL7Cp0mZq^G6XC?WYid%|fzp)O8t{)DRi+VR272<w;2`F4LRdEvM4+BtOi&-Z"
    b"MD_IIEz0)O=%pcn6^k$nBA-L=mOF20;hj<UmP+t0@{GTo@JT)e9p|B_4%P^CvS}kIz5uZO9WQj#l%R?7hMOblak)&>X%Ge3bZVwF"
    b"oOf~kfq}c^8<c(?Wg1K(1UvP3A6Rhypf=(tXu=<AgD{93*=~_`lJ!aX>1B3Hy$$A&O$!UF#zL&aJV>AiGjJSf2p6q*JPLEC4tbuq"
    b"E1DLAP!|D;Y5BFUp@ZIepuHCeb{@uV1_}v;iBX?Uu!!7n>cwH4Xh~it^fsWI={ku$nx<eKI!v8OTr3c=?NLtdX3Lb|IAP<Sj@p-K"
    b"qxBEf!=;@SfM|B&`)wLUKLhzi7BFnh1ShT6D^RT{+JRY_fbEiEZP&pa4O974f`Q8Hs=0AF{uq5`;~vOoKJejVG}zz&7#Tepc`=+{"
    b"!%e*)FqBD~C^`TsFp-;NDH<Cl2Wt^neo*ixv|8kM4tp+|o|7T@hSLc@IlhL%hw%u#PhL2+Ip7y{uvN2{+#sdogB#{_k|c3r8mG~%"
    b"3#I|Iq-bIa)18uwtE)HU7LIic`|8us(6i}thuCUEjbow1ERI97w%8r*R<bb$+bwAy*Krt%ZJgyPSgiLRno|4-PtltI5fR1<X|9az"
    b"GTu|eU&`Usv2E!2%)U)~@YD-~h{{G#oMP(_pUMv?P7`2r5T*$`AH%*?S4-&)jIqg!7uZv2Lv}$_0CpO(j(;V^dxGy4`3DBzxWNi="
    b"nDbSXs?^9-ff%M>OwB`gks^6C%2zZ25oD?;yETkf6Bk=O<YvHzll_Ja2f(ll1H9N{?Fck@aVhW7P%d!5flbmM7_ejZ|8sl%$pVea"
    b"&y%+v4G#>f2b%<DvT1zm6T{L%7xVAAYgFeZLk7#qr^^?O0J~9QXaE2u#lX4oS%CVX|LNEsKM+!Wus_MxRVDL*Gr9<4Hz`<*`<>HN"
    b"AnIBJC-*i<09$07oL*g?z4~Wjz&fM*-ShL+IyFBVjIqJZ6i2}TTHuXQWB^I<4F5l%JTX8}Sq=E}Fi)2?%SAbff-*RZ;>p?~rK|N2"
    b"Pi>-KXg?<S2X)EB)FPV@verR=ctH2;0r{4h&l05S@ODvu^zD{uAXM~%;K#NJlp0x9GC+H20`!7(n$pa)bgn1av*kguOsaVT$$j%k"
    b"-O&3&(esgD-)B=G#0|3A?tqq~YY}Z}0usdZw=mM&ct3e}aXkU1#`S$5{kzYA`?x>4duZ?nBd65#mTuB8w$ngeSaw%nJAh|<=|(i%"
    b"YT1Fe<HsBHiEd!I@+boBCyDQE;gD@1k$KF59z|fJoJMxTf&uDBj+;1w2(?inh&eIko7zo8(o(G<#f;*#-MI9^IOXogTNeaW-8xP4"
    b"Fl$<Sg@qQZ+y!m5;nFxyyeGPVtEKNT$8#aN=?SdalKmYGNo}vc#IT<Z8PyD1rh&7Y-WBM8Xz{^K%v&^D9HY+rAEWx0x~(E)iw@Wa"
    b"I37SDA;0|mFAak^bF)0%GVt+l83h(>j9CYQb(BH1Uapq~w?THlZTIKE0L$qLaSv;2TO7<O6N82HD8J@W7KAMLS$7mDX!;=2V`TJD"
    b"*iJZ2k>Fj4<~1H=5oUbLjOya}mcc}O&?Vz8!5{X(stx5~rg;#Cjxmd~CAx!m(BeC4w2XJ=dKV7ZJXquj#mLEq*|LsZ?+Ru})z8-T"
    b"%fR-WxrstN8{6p8TO@&R0z?N8avG|q6vj9(w=@g9n|sHg8$$%-ki0{A!tsVC(?t^JYXzymqV2dP&{~}o?8;f{b)JE7VM>FGSntK#"
    b"w}x<WoP#Rx2c{546<Lh%=x{h5o)}%NDJ2_@(0Q{AnCb+cSm91_aT+fcA=OdWG6f|9F4Jwi3Sn(2iF4v6$>V>)Aq{`|`QMo5!BP;9"
    b"Ux<54J@AkSD#tt_G{YBQ{nf@zC`li`gw(@0YV`Oe?aAwwCv)!mXY3%}hXvDGy)ce%axg2e-wJobm;v!fROB1XJ>xxl9%y4zX>6P+"
    b"zAJBB@S@UUkBeQf4+>wCJ;D|UsxV%%Scce=ErFrHyGWgW6L@1$MKsvNaPY{|4Di760Q(~bA%*7w|Bm@Te)^sb#>1ll27==}L$?M#"
    b"+2g^Ht()6ate_V9uuI^tJ>vfa^pU+k8y(8fbznihiCx<Ue7}onm7^{>C_#_=2m9lLEugFXN4W+3P`u)T78nV+%CK74bPJ4IHwoNX"
    b"NS#uXSlhP69(^S=p)3l10r`S<jALBiyag}We;cEI(O`2UZ;2_J=xfR68m*pl(4pX~ez#3h^T0rhP-Pt|k!s5#wGg6FT8Pm*CPo#-"
    b"!RcioedUZXz~u?64ww*ewr%g*uZ^8f7>B;Aa^kWs@W9$F4~2jrSeIF4IFULcaEm;;j6)t&(u~BNVgpNdKRG&?O!kd}kFUVU4JfYa"
    b"<Coab&qIV<-xLZFqpqR5n)xmd^&S`QQ)%1r=xtAg#rTT|8%e<qmZwUU&1Rd>=pwJ=U8x_(xE?w_6{E^2GLw?L|L*mbvGs`IBJErH"
    b"z$WZXl?{CpuV(QqzN@e>yDfFpgs`MA@oWG#blu`8yf@mA^t?R5JgeDn?e&COS38UCdr?q+MMIXNe~J6Z`-5-D$LN)7IaT8{`Vq&H"
    b"JR&YIUq(Oz<fvzFDL6|^r$SR&tvES{<NO``8;ttvLizTL9k%VyV7<5Om#y0{wD@=2t}F)!%2bl?R<UX0a?|`EMIqNvViKaQTPF8;"
    b"V#DOFyKNUcD9pooYRk@oRUix?caebj3BWB`VTJ|-AVy$G;;sQ&kDNgl?f`<{l01I#b1>`E0M0s@(+JEckWXN;{ghL1ya|&%JMHAF"
    b"HBBD>BmdgX%us|Op*!wqz22hO&BG^mvyN%&mNq&*v9FE(yKQbc?5Vv4Fj$v?rmHw}vn0<-+ZN{F=j6@%YuwERTD{O)wsU*LXgAr7"
    b"GuUz(<pkiA#xeMi8LEslz=Wjlf(#F73OteDF@{p@WmudxeU9xqb#6=Q9JINP&2VVRWAl07Ezy!cdvj87T4By?8pfgrHYgZDn2CWO"
    b"y$A@)Vth0e8wtFfIL@5HzW3twy}1Qcukshu;4jn}j7qN&w13#(xmg~B;5d6en?|jX=K*k{L7E}2^QktCxYEKKRt8JI2~1U>az<Dr"
    b"E4OY>5j`w6Xz;WPTY0c{Uscg7cMXQ=f&~Fg<JAWnT_pUke>a>Az$!PcD!+@1EI0(fyOiq^7||o|UC+Z9R6uOtGrh}c8t;H<5&B9%"
    b"ADzI<MShzwuW(M26+1O`-j>0?YXScUH^;>{{<JQrKWR|!5-=0tVGR@TK$^l-0RG$X@jro4$r2#6Ab9Pj2>&GBL;}N`?HJNLxOEli"
    b"GdFDk{+*jcCxm~-r7*&Oh44>6SwuMl4N?`46RZ{-A~@?A+Yc^#w#;e4;I<$>Nn-B&8}E@<1?Dkgew8m!;ysPJIa!}UZ9#kSM~0Hc"
    b"lLby2aelxACF29cbB73H#v&+B<2>C%_UMu87^g)hoE2N}00v+k#Kp@K1g^;m!w!ZqNE|mOQE*G)hqQ(zj>o@wOLq+@EF}dPqP**3"
    b"bQ}*IiUO?Z!L(a(q}0egtH_~66@`O=SU%9f|1>GMU|v*hRJAFrBnMVM0__=jw6f_JH0u%*BnGa?J&TU>$8E_y5y@BL!S#el8TYPJ"
    b"fG<jqw%my}lwPDj)_G>K`ESc|D3vkApJv33gR`2w+MJ7_r4Godn427J6FbeNI_9T9uwx#deYY$*Y!>-#QHQ$GAdn#6sGUSeidiOe"
    b"<HaB8{Us>)bPw}558NyPOr2WybrNSW$bZxL{@wIsayGf1Ous)pKe_n6Fk~<fK^x<Wsx8rp=g8zbGFm#3Q?w;SRtFOY_4=GzG67$e"
    b"LnEw4tV60B*<HPPR%52Z7_1a~&68spVL&S~!IF8Y%!iw1VkXmirIs%3(c&0don20jrZk~CKHG7zZz}QS8nx1|OU$&J))sN(^v<uH"
    b"%vQvW26bAM|FqM*L@G&f7k_BDZWz_IKGn;$s;Gz@RN+;bWx;8)si@YJm`So3dF>Ia$(Cs5B|1*cGF?$OMfNq`8LXTFv-hLE<XRvi"
    b"7&U;_`p7H^ywo&Up$Zne8LX6O(6oVzRF24w7E!gLY@7=;rB2Eb<x)>24Ql1c2gA|8+bs@P(xnd|VTieJZ5^{?*b7U&*`DkY^D0ol"
    b"xq!u-x;|iFne+<wH`C)fCD6XAq>zC{E-rYDNm_*QO0bLrbyHe|ag}i`8LFhc$el~uBe9jo_EP36Mpv!9=Yung#U*YSsx@nzEnkqq"
    b"2y-BU-|)4y=3YP*kxZ<YccVo}O>i{^g4Vr3K`lOs2&X-?=e82ie>UDf7>|!6qPD>vvt%QOJuYEaS&rdo=nq^4_Wp2e4_z5H3Q^(X"
    b"JUg7v?9mWS!e{P*ceH=N9zENiAMi)trbmZ|{BfW9hg6?MQ#wk+C7=S8Rm#$G->ICJl?~Qs`$uDcc*KUo8qEZy<N4uu#J?Vl4re3E"
    b"AIFDuzrT$<siQPp0xD3|EZZ5_GF`r8Y84q@MN3!peuUNXXc~S)OtC}up+&y^mRU+-pjtZ}gQ2w&Lrom}+_rWfzKvVJV+D!|emUw2"
    b"Jc3&oBz;;*1;~Q*1I$zGODUL*{&0&ZfFh?`MQCv<W`mh+vuitx)RARK%~~nAM#uyjF`Gs$ffOIBnlmv*S8-bjA2F)gM-fAk+|%jE"
    b"daFiF)>ZCy!KP$P;yCeBQ_jYSfyf%ApkXi8(-5l6%q~!hq8d%9jbbA4e#M;$I5T+dM4cU$>e{V>)xC9t5VvBw=}Iq4aiPR62;L)u"
    b"KD!IUz6rwF$9g$z!yZ@hw;=@j50LkzJ{G@CGdfg0FC||BsKLcztI@0YgTFT}>iEHJkj6<hJ#zzMKtc$UvY7x-2sM{VucfA!M3b-("
    b"?S@6WeOZbgijn!!AtUDZVjb)NH&Z4Q8<x$6Wz!25^bFKmzi=DQVTp5C$BEbqytPI~iXL}YT6XYZ2TBdQ(t&vb%>uGk7S`6ADNx(%"
    b"+XSmH`=1YEsT3rRuL!ZZQ`bC$#k5}5PnjN3<6|$)XQ_+jd!_(Yt%O#rsMen<pBO}^iDY+3vYZnB?K1Fv8p(P=+}i`;z54|XUK3{i"
    b"UBR6?XYnB$upM>9Y1k^)^QskX7WqA?Zu`C<(nViIo*~`8bClXPomwla-r#?2vu?GE+Lx-X#RpT>H43~uj!;y)SYHLVDt;-U`}_0x"
    b"%&S8e1uyj=1*_l?`V#F9b~%dI?>WqEsOwFs){uA86**!)i&f9pI8tzwC{!_<yjHZ-_$|F(&0_R3#Z~Sff+#a3_5*=*h&zp@oakbG"
    b"DkW`6vMAkGgf)j;Y`wtGjV=uX6zw=aK2(|mFK4UM{;LBvcqE$VVV45S`g-FD*0f3tV7y`#b1)4IGd_O#<>!AlN<L5vS89cNjX0Sm"
    b"-Kr7gWl40sN?HwdiEi4vp<3loqe;{<o);yHgYm)szTK#tkPTo>nU1_rm&xOoHCWLsE8+8W)#DfT3l3<Ww5(gb&Rf2*Xo@HRW+X*s"
    b"`&h31W<hLIYHfJ?yT|$d?uc3efdA$NGjkI-EnFLI;^YRVpMbAn@~!Ktc)(usT?!|cFAl%XCd&bYAjDAtpd4Fmf8+K;W33E&7qCn&"
    b"XQ~p0v~I-}2=)Va(@pW)lYsG}8-}~H#Dwma?1QlA_bvip%i$N{^5#`wlw3MtQC9sc_3%|C0+&b)Ia?=@-D?mryh@crM=)a9CAxZD"
    b"|7ID0@r6itxRxUEZCPN>SM*n2Phkn0x=|f5G96OhHENDy@l4F_Z}0#zf;!q968haJdhxbX@5dM~`QuQ_(s##Py9k4U^MZM?^Ak&#"
    b"^FqumsVjsNL@9+M!GVA_#vxi*zpag>7+Y?1&nDdC7v?OUjf4*vtl=xc`YGDAEhi@n(6>cF35^Km+|!z(VBSi(ne4{Zv3}XHjcwDs"
    b"x_9xJ3(ubY`-fJz<t^W8BEMZO5)g52f2qAs(XvpD>liIe+PI{_aXu%?Z?0)sgUWo^;~MM#WHGiHEX}E@<blRnU{2CF{{KuLORUNW"
    b"Y_Wn=a`|OrjnGlWXxpsWFHaDPOX!(x3tC?3;+w9rHUQwZ?x53}BCkvJueC9^v!Z-oXg7;gZ;WvlMBj0Xt;g=IDECte4>yXFl^Yt?"
    b"6VhbcC9Z93VwRV;s)LVNPT_7~aR>F7spt~%tFXY@;1PS>rf~!B3B~kPx7L1zviiDEgkgL=1WgE{eS;cz5uXmd6fvSUQ>GzPxJ}g}"
    b"BDPv-E#3(_<1!KLPGDoIuuYds@ODqxod7sOt|NoP^Z+a!u>a-dJ6!~!^^)dqnYC_r_n#I8@&fa!k=h-`dI<^pt!SZ}N8S=$4zQTe"
    b"{b>6=Xq~DsMf_^7;&)aFyjhTe(QKU4nB5)wpZ_MM&0_ZkgFQDdoZBM(E#FZtFEetV?zqVC7DD$JeG-#V34KtrRL)5Sv@+c#!d7k&"
    b"g>k$VUq$_rxVy*{Lg#-0P)h>@6aWAK2mk;8Apojn(ZcWn003bG000{R004Alb98erZ*y~FF)}hQZ*yc{ZDnn5a(OOuc7;=6Yuhjo"
    b"{hnWO3mLPwxN(wo>yie>S{Q|vmIcPZ1fy7IN7Rv0Np3J>|9z6JIQEuq0%Pmm>D|-4^JoOihwC4~ElZFq3~nfL%~FPP245d;gXviq"
    b"2pQx=qwI}F@C7&InF&d9NJPO+bVsCCAX3m91f@mt2v=p23yyH}9g+=^F_Ds#Ksc?pQf$w9TS1E)+ql;Qvl!nM8lveeT*123h@8Y^"
    b"*n!3tqeOSZpKMf8La9Wh+K{A1PV(5v{%EuJ@<jGt*4gF*c@2m{S3H=xgHJtwULnWO7Pmr{5QVdGIGL_ma3#zYs>3ATlTyKFZzmMe"
    b"3=cJZSYyU`l~V~y!Lus-CSq4ABzVlUK0^r%77)(O>k{72s~v-PFz%i>a5epm*vfZ`qo2nvz~s$341XB{wt~w=)#K>mtzn$Og}V}R"
    b"dioBo%YWX%aa+2^oOy#j*|-zpz*Zge)ML`?jEk9{&ak}TZpYiUg&(Fbcqoz3*dA*Eb@I{O$@#fcsI+7}gOuf_r(2vm0ZcRVbNp@O"
    b"tHCqL3mok7LJ^rMug_5krIJ`E8mEHm#cS0cHhjJhgVY$1d*dPW@0e1y+Wm5Q1zBG1Ht_BKuJ0dPIk4)D&W(3q7&_Vhf1Eq%Thj~c"
    b"&_8`^GEX}98&FFF1QY-O00;m803iU~PJv4Q6aWC;PXGWP0001VWpi|MFK=^mV=*!^FK=^mV=*!^Ut@1`X>BfJaB#&uYjfK;lHdI+"
    b"U|pRpS+p$4w&GZ}Q@Od!R_c=7RFcVURVJsRNyy@cB6WPo@;bWTe%*Kx06|L0eK^-lMB>qCG#dRvgJ);t(}#cm`{}zVph-?o--a|P"
    b"qIpEKYx0*5?@rGL!_zc7js1dV2mcZ!L0pEEbiSl{9*oB0S&-(@a<J%Vb+T$nmudEdbyek!A3vm7R4kTvT4Aur(j?VO=6R7(-)Iy8"
    b"27ZxddKt8ek_Ww{SU|t<?%?3;jC_ayI~t@(NP;*GzLOQrqBP7&mX=9KLsF!qSWuEsKcjg;qNJb?G#ilLUVk9Dzg)#MCs2j3{21Xr"
    b"kuZ9Q3O^o@&(JX~i&a^W5AWU)Uk#E!Mn$l|ek4hkQR2s>h~W2uEYpz2`QQLB$_u(#Wu$~5Cl|AV1gmn!u_L$S{KfG6#njczr}=CZ"
    b"ZD?FI9!)MUhcAuRNgh2UFg<Mj7=^_GVP0K$tYAT-heZJ;<H<$i81u|u(rS#_uqPVq6AkS2-~g7S3<~laqs8+9fj<SB_x6C`8)%AE"
    b"_h}lF1$2c`=6;-0Uc62tKtEjjNkF?j0S5m>(?k57s#1hU`nSCHl^BMckukZJFQ-~5@3=kKR_K0?mcRk9<oJ-e@rH4So4NS&NB~R("
    b"ED5D@T6yBH@<oco6_rp{_!$-qwfSack{~~*DVwADMYrOMry!<1!j?%RLo_GdLjk5oGFp^bBFC)A!h888usMwZHHuSU5P=*Fv8e%3"
    b"Ho8&xlOI3S<ZsCzZ~yukuzLUc@AjAgPjs#ziWZ9g3jC?oYt$qEO1h#=A716!NQ#_~ks?7r^SrCx)A>B7g~zG+2;zi#RpYfEm*QO~"
    b"VMRQ(KOztU8z2b>2b^(X(&LbU*1O6Y(G!+cQ9>^2E5>!hX>*^E>eJZjhD=l=Nu9ep(j84;yNNcZWZdiZ$dO=56O`<$ShC)G;_kgY"
    b"XhOP921aVEy|QaL`^gOg9L-l@T5D9>3wq@ixGJaSP#3PD<St{QOj|JFv}{8I<bfND`lz65(nlCOyuOD1Amr(cW?7nbJAWj3xmu-J"
    b"fl7u+6xfSJmc|{61QoTlxpJc4frutYM?~WY69sL1=Zk1wFlAu!hdG!MW0Iwg$p0u&)8&lNBR4l39B{`EQdRQ>ko=-Gn;z^>>V|c4"
    b"&Am2VO}aYxX=}@!p-akVJ_r&4m#teW3=KlV2bz1Z`hJr8K@kCML3lqc@6#BI*Q;sO$<H$X=>`bnk;^->%IG>u%l!HIbmS59|LvA{"
    b"Qz9o1W=yE$s1iIfr!zDw#9JIC^uC;HEvBX%jQzZrMH%a3R&&Jxc&{nf)B>cx9@XBHH2EjZQmxz?CVRM_E&Lo6?RYeqjLs+H$*8mj"
    b"W4OraSPCxiSFi?jCg>+Ow<jyY8BVn-UIC|MvyhrnzyJj+-~gkQ3N6Z)xXbqjTP<!Q9+7z(hcxRcKDp*=-sR<>d^%^WU=ZZ%j>r2("
    b"X?}fu4>nx()H9hw@3xLYn$CRKA!*XsTjOOx79B*f40Bl4In5}TJd8a1K!W)jP}ZwGf!MYLn>lLxLw%C0KrSMyT(5eqV$Z(^;{pUy"
    b"x}pivE1+Z^ff=pKJw6u5j}Gg*%01j1e(c3`P2)e4PSw;vM(=_4G7|wFj0A20H1PZ|1T#MO?w<<4h@s*!sbzqa(?Mt(@5uvZ_rjqU"
    b"j=XSejt#uU8)e>ucdzQUm4%8k>6+$*FiLDA1o7614uY_V0#cdZoMD57pPi5djPLyGH{fhj0(NkH7dfmads?%nm7n=>45s<Qe6?yr"
    b"+NorvY34`)_LWWG8!B0bzO+CbD~Hp;-(&9>e>lRTdsQqc(-q*b=FjA~f>#@v4_u@3eJOXe>31HHuq-Spw^@E123w#AJ(^TWFMu-u"
    b"Cqld*F~Eb+FZ>yD6|?j<<I#`~EejEwfe>T@8G6Zg1?Es6r%q6Wp?9%$UcavtM%`2djK;%Zfabc1Z4Lb!!rGn(y_yYUi*Y1jlQC#b"
    b");R{?165M5_50+GTnvZ9`qb^MZLt)0Q>u4k@K>aRza5a_9fo+PJ~8%(`_~(8I?P%@fwe$W>c&Q0Yo&NrHMysI0JqSSZwLU8RIncL"
    b"-=4xIq=C69ww2=Zvt=dA_vZe(t0)~cOC^Ie?;e`!7}-^6VtC<mddg=(k;P#7jlo?wa+AXR!+wkPEJ_dxTUW5>Oh)U2ZF^D+HS}sb"
    b"-_&N!WT+`LeIkgDCJ1E_)44!q8rCf9n*CyW1?IM}TT3~h4Y_*&hxcO}OFw}_&33Mo9%7c3#cZQ(E?M?um8ltkk`z@34LhN$C<;pk"
    b"%rY8|&wKj*H5-6CIvVz@cKgAGuH&IYnQS$+qRdHa9cuiAdbFLh>gq-6`;GSeq&>5+SdAeKn-y4uhY#@SiTT&#;eLDWr}mSR>A2Bs"
    b"a+8kYj9Ga#dCkqCjV+Uz%?a#*D>`wkcvXFc>pi}_bS}3IPHSnbG9tRcND&gPMrmW)xaL`>gSGLtb+7RQS}F8VcN@7+K~{dT(EP$R"
    b"4T?0oK_d>_Lgrmr?w^dtf+wcpu*1rq;csak)_gOj5~R5Vww;<-#mYQjy}yXmq18mzI(Nl;6rRw&!da{X@E@O(J3ym5+l)uMNIi#Z"
    b"QV-6s=1kpwn1C6MPkcn=4#JpCP!rqynE>Y)mb?LHz&1>m6PRh`F1U8$HIM#DyS*k920@(WP+zZR+lRH;&pqOsmidi*Rq12L0hR#?"
    b"Kr*w5{r>Uw`!{6A^hJTjL(<rwNf_6MP^_8JRs7U2vo1#j6gq5U*06^Lgm`M6@E3i8B#d%k&IC3I4V&X&_$RkXS6C8A0hBK&4Z)mz"
    b"d1-c5TS;p_mU;pN$?)QZTeD*9*Rk1@9^p*k=SZTi$>i{G?vY{7t$*}=YVE7K@$WEAgn|}?&<a6AH|#RL@6~dOnD#9>$B1Cn{Y1d*"
    b"SL5_tv;N8fpihSKj3deyQWN(rJyAxt^}gECdEC_5>euhf)ilesh3$()5HO&|E$>wTY>|R)6^9P{7zR8Np@<LF5$^4*r|S&0kKez4"
    b"`!~LgD<_8>JKYjdzK>H<weFhE>??BopU2>Y9Dh9SxyE8Xi9<?Mr!PtVD36uu;(*uUlbm#$M0m3)Xog3kj0o&N6vW6sm`q@2u^IjE"
    b"lIDe!55jwqC~OZ704uWeqoj)ue)bS}JZf@+FKbD0#1kvYAv>H9V8qE^kv(af=L?uhc)ZP)Xu0&0@OAc(cR6SV(>_r%*L`+hh7WA3"
    b"3DY1g;~2ZIzn*`q_0`P>oIXagvFXLPsVhv8q+rq~0kq<cZ%HRfPqC=uvC#j_Uyo!h%(Vkb6)D_l8<%cqP@>~42cNhHkE1o>S2f20"
    b"?)@TIz~C#4?dg?>8}`s+ZA`aIt)Hi52Cgg{@$y@%=GV<B$%mkMz~rS_*M0P?^`560tUeIuh)We<e%{rVnMztB2N8@L=Eg!Oj_0Tk"
    b"(7W$u6!Qc!kS4_}0I<y7JGtw!?qEuw4Ux{pYp?ecr$%p+wI72e_wg_P_DNveaY;$kbdoB39ON|I!s82dXromQc_o_XKb$_6-C@K#"
    b"Tp=)CGXB=&c?#03DE;2;A&0#A+wZ-fn<R;8@=z=~y(Z3ymi~iaoKZXDyk|Klgr}Z7Kl7Fx3ZAUU91?D$cNtt*vghsAiiwKcl{t7>"
    b"3t<)F+}QgJ-}jj!Yt8sUpPD#?V!?4fr?D<3q_-io)w8y7RcjXP7Yzoh)v}{uZ)z$O^Hm+n{2=~5ej&{gcmW<>>944z_-jT%6VDRU"
    b"F2afkBt$mjbF4zAnO*QG3!L3~Y)tDe-mS(w<Sp9qs5hQ-)*GQ&QR^*LK0ghBdK6GrUlj$acc(A|-Q4F%Ey1dMuJU!j2;4Fc?%B?g"
    b"@yOLB)&WJ0_M;0Zu7H}_#6+TsHE`GPiT}vlq}wVD2M^KG2k<~(A~T_hO<3B|r3CAtF+I5xl6kgy-daMmI@@5d;O9mTJ_XAw>Zz_@"
    b"Bed5db6U)NP}Z>K{Hn6b3$A)vzAiglTb7%;ug)6c8kMNN1tW_i!m5}vwAEE%H;*!~_2v{)whSz+j39Q3@93X_peXEBt16i>gSe$}"
    b"nu*0@hh0@k)sG$JM+sU(Tsd>`=t}50k%U*i%aPq!@fAlA_JD{lh<BDWCC;7k)HsdfneSSPjK<W@>5MOYSc|EYIT{t83e1n=J4Bd5"
    b"JgpC<7go(!dYm&m=@I;&namB)09{`v>7%{@9~Tj9k?x^kc!4J>3~9q4a|JM%MT5Z$zSVAxsk`D9*h!<G>Uwvpk=50a8?SZVsMpJd"
    b"X=-B=-w`RUd(bM#14_nye8E<zSVZ}Zr%b{!#gwjQsLJB5wjzCVF%v%#NtHQI!T>8w%U(PqBRuZe8O(V1_RE{P6V!6LfR4?fpeQVZ"
    b"O&7<?AcOaIgg?-U2-1-56ZpV(JOE<s>Q;Z}9WtEA{mEM+AS%X&qugL(**z@F_vS{sxo$JWwSYe`<CKNRy6(e1hExC-dUSqy46xeb"
    b"HkNy&e4-_|Yp4PTxFk$jiYMR(_Oz{K5h*7Gc?-{-QS9K3HNcoPI#{Dd4%0jcfXbpAJ1D3a6Gf1iRLVh$779AHK+t9~D*m0FvHV~j"
    b";QRRbozmDK)&UB0!dR{e`7QOK99$_p0$%}>Qs79~;xV+bLGt7G#|X42Pg@27F7zDcKY%Y5&{Y9Kk|rcfagZEjE4ZT}SpX))$Fb?4"
    b"CKbDC`Y<CypRzDtSIyn1hSHvk2VI7fN+7V5wWM!bORm4&bl$o`)W-5L#G530bq3=wp4_G21jw~?9@jMO%F1M`19eM&q)nBv*P4Re"
    b"SK!a^#OO@fXimVtX4x47wv4cKWM3*puiV!Y!+hy|eX{2x2j6`AHg&RCW%F~OM=CkHxjl0vc<7&nhcDR)WOIAwYgElAZec89G)*gS"
    b"3_hB+wps7drsn9hTL6bB$D43tPUwK8F@YUeVd{~hH{I1^<Y{>C>Y)x=S>zP{+jw|rD%hyE?`-;gwr6FxhG}h@?I{j~9l2_;qXszm"
    b"_tXrlG7wEOA7zAQ<hMa*qQP_sENIjAzLpnYz<NcFDsSSt?jbbI=Vy?w3lx#9Fus`bM~q5cp-jQI-ah#w7C^uQ;9X9p?CFM_znCC6"
    b"c-aRz-MIpZo}$HfTX|Vu8IGp#0m$E`djpmryZnL6A#QhJ{7fh2en7VezgFw6+3wg`+XLIo_{26BdCl@!B|GNiA0=8#6xN2K`4MI8"
    b"TE?nCJA>bRLaAU{7tFYl&b9E&Me?$ElX+(juSU7iEMQbhrx*oQEmWk`zqA&a`Ug`HZ3Y*c2n%hM(SU|Hh2K8>A?+?U5q0A$r$rHq"
    b"(~0{sAGkn$#88>^Nl28l#%Y399bOO%7JdQ{1@U|~R^1d+bCAyIRhvqwqH`_!qR9?(3s((n)5vlywKyISsmXQqjrd?=LuV3Zn=-+C"
    b"P^m|nE|$niF^t;;1wXs5!azMMCR9xoPvu%Pfx)FBfXq$|Ob89QZV#H(3(yhlaA$_7+x_C_c03=NSm~kDUHzrpUHbWVz4JY7SA%lA"
    b"JC-cV{7%?~vh;=*j<0qJZ5DpVp+Sv~F58^zzoyCQW17h;HvGW0(`%QqLUyn&198SHaXgiXd-7J9c}m*OZPrZ|nI@~2LF5pJ!(9{r"
    b"f%2MN<v5LD=J#b$V2-SiF5v*AjYx{*a(5T396EBgoP#%?K62?K@1|m8m7T*5_95GF^8)Ep;wh6OR}D{@u9{An8V{Z7sYiH}HSF!S"
    b"RN8D?iwgfi>55Gp5BE{-!;+xCjq;v{6|wT6WEX*Rl=M%qrTM`sh{SR=*f~lSEM)3O4-gumJ}%(<WOO_k59=|NMj>UuHo{-~8bUya"
    b"-=l2#h?kS+Q4H2#&UQUJ!(HR)`-=Jnzr>Z3bWTQtz2NQ&5x4i%!_gIOhF5#iX1lWmW8NP!FxU=J+rjF59VkA&I6faTgxK|1hNX%*"
    b"0=HfszvOG#+Z!7mpF5}Hm*tcjUIkiFufL3B4DUOAYK5kG)=@UQj|wL25xlfQ(H}1N+ehrKp@4FDD>SWs<7^)$6V9HU+wV&3?|2B*"
    b"6EYDK>Gw9d&9JbZ*v}M)o|tbWx770OcTdH-awiBh{Z$jaVlG`>X8v+^@ACj#r7u-!pFQ$Z=O6pYR$KYp$+PSFFj{$EKj7X+PYaVo"
    b"7&|<(QeMNV=}ugm9WtF!N2nUzf>JPdz-YXx>riESk{2^3MHW{*KG!zjFZo;|Z>@e=dE4mFz-qA2xB4i;)HuzTuFkY2B+5YeD;tEC"
    b"1fasP4k$9}-4sieLE_dhn10sI_m_Fig&Xw^^tQ}fd7P}}i1Osna<A@<Nuw`i&S)zfe#=igo3@RiW{-p;et2u2jDv|Ukkac!5mZ*A"
    b">Gi6#ZNFmlT*Z<rI3Nd9hN&3mRsH)PXWA`rk#S$8dS7dYf6d#ZmIJ_k_h_$HNq%2sXAgZ%)bsS0w<%Jt+Az*Yv6eRTGp7{tL<K>_"
    b"_wxQ<zc2KTaTmNL(1EAl5*j?WZNvZPlNl{E(-xVjXBaV0+)aBU@yH!vsHGz{gcs_mNt#FBGP=xTf}dR^Xj`1hoso%M;z9>r-I)HL"
    b"Li=OSOhVr?zJKo7x$Ap%yYTE=SMF~0y~cr9SN@u(zvGTwrD%nw(Z7z+HVf_Z2VJY=ziQXwP!^6RFJ8Quj9!+_GT(WxtGX!JCc72>"
    b">QfHQQm|@iedM8kTffkE*m$t9J7!#ea(-;c$Q%hveo>!i%^Fq9D9B`1$z9hNtDX)-PPK%g-her)T|0MFC7OJE^XZRwpLwc@9@wig"
    b";q5GZPQ>a<9gV3es;&BrhYiH~qK92=ez0TrIEoL=G=3N!zb8=UP37ZO*wuAiv%4^=T!mw+RB?9OIGPcn5x+X+t_tO8_HK%3-#4id"
    b"x4sLiChAjHwl^ql3K${aTeS9ynRJ=@;9Fm@*rv@Xs>oc}S7Zow(z&>N3R6a?`X@?w;s$JuBf>(P=9eOno1vJYjkSZvg%1qhi2H^5"
    b"^3B2j0#Hi>1QY-O00;m803iSjWNE)33jhG*Bme*&0001VWpi|MFK=^mV=*!^FK=^mV=*!^Ut@1`X>BfZc8wZqZ`(NXdw&Is0~%%5"
    b"&DwIG$p(AdHtiPI7n<(j4nZKu5*-tjB`+x}@n!ShZ)W(G<hB74ku$^LXgE(Qzx=|^KfU_T!*`<Kwc-!omb`AoQgC_9-h6uZaDFs>"
    b"*vN-f-g0?w-IUvkvqq_6mZn+JD6wYAJqACb-fUY|RA1Al6DGOhZB|d%1^`)+Z_KFKwv&MRBAp*kFIn4dGI_NKF$h|z2|YU%Vm6X@"
    b"f?sF6&KDI2igl^7T&{VksbC8v6SZn(CV5^?7{6(Q(X|vUk7zIEGZaHF$;(nsSedtZIK0Ncy+yc&kP99PsM&ORCG6J0_*#!c9fX@p"
    b"+D5M$?5GO!7BJZR5=f+(sGZ7+R#szFOP;AVZ?~XfH%upN)n%fl2OgAprgkuoIq9?8<T9@+Uiky;;mvXN(H7pQ_}m;nJbgFm!b#bC"
    b"@fp1m%(9yvVrmh)2vIG@^p`#-TSRk`e0lHigs|5_a#n1%M)f$NwE<S~iWhCB3U<m8XE><oS$fG%Pgy!WSf#09m@6f&YI~Tl#4msF"
    b"!0pthr9H=p17QrcwRWJs|9#%hBSy&$cUmC%m6h5Uw3UmdCypqvM6Nas1Qj?u(ZsK0j1zYCsOmc3DfZ7~(<okEaUDz!*@9n*nkdL?"
    b"mMpn%;!7WgKcR^1*Hbn-SWHj)6khDTBvy7LIOw54<UW|!CF2#4e_tXq|Bg@=5R>8CoArl%DXr@dSNKDQb9EMqra4a!R@3P;olW`l"
    b"Fj|K{%SN(9)Gfc_k_kAg=?Of3Wsgp1CfLtxHe6+QHL>wRTppsvF2qmI*w4r8*(D0=qpF8T+Pr6<I#w?DO-7Q)ycJE2)@c$C{v2U)"
    b"5s5aK2|JPstV1N$OaQWJvLSHMG%cwD){-XD>0{8w^l;)iFSaW4$t3YZV&IT4+9ha6F<8g`B*+Qlyith64|_~dO-V5B^B`rCc-F@)"
    b"1APWwwy||u#K=nj4iZ<yisW>oQGR4-iHjbwB-~oXxG40ZktDxGR(|YLW5kyXDe=QS3R0US1vO0LwFq}Q2%PZmAY+FNh5Rd1&9c4D"
    b"B?rT?hmPP@thwyLfC-m%UO8~gX_<pr0_yQW>6X;%fJf25Hmc%$lQl`Wx?E>D2-nn^(qfYmz>YPe5RLjIY#)KA$dyWFdeu1d#jfSL"
    b"+)5seFxLle#qDo9c<FL+1zF<TqW4Gw@%Qs_uQJ`kW$+r`k;%W(h&X$Z#Y${+9{ui{+t<>@H^z+Qu-0$MzQs^ej`PYzEBRkrj$trj"
    b"Q<rNU6dPLTrg`zz+944ino8goXc^k3_{tVdE=yC#!d^mwuq=m6sCIR+l1(lC$EBh)(ynZw#7lPm@r_<}<ckJfF3KCM6n!lLb1Vc`"
    b"Gx)_qG{d@a!aA6DG+*;v&FlamorUN@x~H_TeM!H9(EDS8GEK=zh*~L&St*aWHBy0qtJxh=+|qEO3GV_*khwD?oyK<-Z&TinRYAA*"
    b"g^dQxw&vwWHa6s4NZtkHksQ9ZHMJZy2DU+%PuR^4e*v%-s(?bU!rv7C0J7Sy^P(xk68YjOa;XZ_QbEtLx)x=-3P=EHTRKGR&ZN_i"
    b"QUjM*biz|qd7&X_XPQt~q%bO0d3_b_t=j-V-4MY}FKC-KuOhPNhHS&7Xvz?!Z4*$~#ZW@BhGCS1=yk5X;uiGW4Fw>$ug?t1mdZE7"
    b"1pp1%z!bFtk4`^ITbY}h+I4bJn%&NxLx_uY<khBM{_bRSb&AU$+12`-CSEUQ73^O$^-^4AZL?u!xL!kH{Ozht_~IQPBS~O9i4RkO"
    b"t#%_eHV61F3>2JRj&cgpfvZXS5`|^V9$})AYb*=6rYdH?HyXQx0A0B;uJtDrVp2p^tzR?mr*d*yds<CGQ(P3nQ;SIZn7PHwdpxnP"
    b"4w=H-to4}Gq0#|v?r;(3n_bNLW``>yXi8w>i1EkM;w<E)DvwhY(mO~>pfrNb2^LAyf$=8x>WYY0+Rq_6Cwde>cMiG>pk%IY6mqwb"
    b"GSiOYlF}qVnfAoQ&e7Gf<h3Tz_8hGz+ins&k25(${-@CWWlPA_Ew-?35P0#Ym+$`7lMW&8&wf9Tyj#1q@2@<E&p@X$D~8h9lS`z3"
    b"<AJls$Il4%!ox6QAn1>C4O@{9{2OOo8Z!Um{J$Sw0@P$gO{GDd2faEAO6u2dUyW4bs)2%OnQb?qGENLJt+NO0{)$+17)djcwYv>Z"
    b"u%VqzFZcP`9xvPHV<R3GShlh2-l6&<jWpdPI!{HKcECW>4yHBTS16&a(jA~vMwv7#xz#33m%Tm-EJ<R{$(B`qmDmhKwW+Oo4OiP|"
    b"qFZSYxz)~1cac+4`bu0Pqu?m>wN3tsD+9<2n<WI_yy7wnvzwxBL1JE&iOX$tE_BM2^%9r=h!4W^q7@x&fYVWLq!!t^YtKysCyg8t"
    b"1gzn(J1((={zr0j_Wteb?CituFW#LcWV0Xse4o90`{68m@#pK;XP?iL^ze{%qU6oMS6}}Aspqc*{`lt?3pT;bx-1%VYy+QliWz$B"
    b"(2m5n?MU?PNJMrdVmlJfjzS|5fsu^ZSBah^A_EJ}L8H7ukdcYl$i%?NR>;&GH+d&1BE1~svAwy^XTCjobMEtBFT;&yy^)-^KjRJZ"
    b"-7wqfT*r=Ds6jS)i?<ZUHk11l-lEg278Yr7><I5i$Su}j-!8f$w5R`ms6`Sqv1g`L$N8Jy{DqtM%v*P<80mB+-ivew7)3e*+ZXAm"
    b"v<@R371=J*QLP<>CoI>4@Pu`GRKeiQcBYemP$TRH;6agai+Y;)PT?+O3(ktFR;_Fny2GzpYoJ#30HLGkmw<dNmf1pLo#Btkz$ggB"
    b"P+96I76Pc&9q>d1iJm@wV$aUNg9>-RJ-+!EScjonY@uT)nr+>BNv>s2Gyv#QJ%S8wiyUU3RM#@v&qn8<L$aTZpg*FxdsK;<FSbkU"
    b"fas?7=!(~i>g&uQt|hNe?3KwUJU6-r*@zonF>tvRboI+dYA9W%94Pkj{1t0DjBGo)OR@Kd?CqB)PiFJMl?g_O=*|QI*eT+(Gf&%%"
    b"(>mRB-h>cpICtN=EWr@hzl1PbPxfp%VbBim^j(AYz{yw_OOG4+yX#+uXwBb7Um1V!8=?6ksK5W+vD5H7#Scn;65NC|sx$#Gx*4Do"
    b"094UbjXW8g4PaoKEciO+`B*4Iz;d|E+eT754Uj!;G*qMU2k^1JdZbew@2|)D>e1!HzWVvGPKDoWr}qgGe;wG@PLHe(+Uod2>r{Ve"
    b"O%GPjr$5+dN3GqcUa83ogZ&`X`@>B95UHI>ByJRklppo6&|J`wVktrFzFpcyWOn3wx6f{!5Etp?-Q9#mpxF>K1<<%F2H*1`4o1@b"
    b"7VLW*ho#<PwC~fNC)hCg1wtXTVH`qd!C`kSoh4IkE?dQlisyB;W93$g`id>8y#7i9A4Z|#ZMTw_mLJCABlZzcQU_keYR*emH%uo_"
    b"rgrN^Q~7J^jcnQm^uUT{4FN@{ratm6uO-TK3_lJ2{RF?Qnp-*d?G)U)%OwLbx&C@eqhHzl#KP!-pHcO>gW`xIB^Y;}1j1sfhCQJ<"
    b"c=;j0b<hA<{Up&>Sc(`VVN~uDQ(b99Z}FSC(!4;X?jtSyiK__x$pPI?D4;AgC;LSRib|+VD$|<M%fTB1?^_@1SLzPfrXy^rYUv3z"
    b"KPYEFJ~tbn5)%9G8CulY6lKLW+;KbfRtvxS|CR3jA5cpJ1QY-O00;m803iT6Htnr@0ssJ)2LJ#b0001VWpi|MFK=^mV=*!^FK=^m"
    b"V=*!^Uu|V=Z*qAqXsuLhOB^v2{XW0qRzYXFPF+_Q#2p7(3Pn(mmO{bG5@+sea3+x?qifaw-aK|Pnbj5h$fxAyKF+!KB-`8Y?ez1H"
    b"^q3aNB&J6tGDT+;#Q}UdJx+H&3{x)BiYOG(`i&r$H37~FjG}eQimE9QG9m=I&jUjtRY{o&O_WO|kkp|~d*Qsmo1Wt>7K)2JiVDu8"
    b"!ugGWM(5fcO%=>4BCn<wL?Rr*a6TLj?V7CimGqbM9j*2hr0#O=yz1uD?XB{<;9N~fSqhZ01vz#(Bi(_fP;i1Z7x(ZGfnK@?2M3OG"
    b"W|HhrRqn7)x_jH;_Ik@B$<6NJ=`D`ejNdWus!bZI)HTt9)Yy!@ql%=A{b|8w3mPWrCBqVGBCmDa&Nu<vf(4gej$2YS=#sa0bOv$T"
    b"n*1=F=Eg=_1+w17Ae>_gdr45rtQi*&dt4Xy%9V7x4E8247?^$1i!#gMdpz`rV_WI0#gX=5m?Y;3WEsT!@ZKJij@c7nrQMbYdSUhH"
    b"dGnyt)W1+$iZjbig*1u-pUosH9oi8K0GI@mXW@oNY=^u7@lIn{+e(RH^3H1M%;i0Q-dMBLmEd<ylA_TcN{v$#f{S?VJEM#$N-E8|"
    b"gil{To>;Z5C6hNyNCWqESB=7sV|g(B4q04<24r$*L^Ut5(r642-=^Vw&0JgGE1a9XpW(t>Vqx~1KiOu#{%iExVvA%U@eZ~?)d=P~"
    b";O?K?6TRiMggZeMzVtqOZ*S?nhB66tnsst`eDoCal`8#Xq84pP^KXT1P`@b3|E~W)XF4!;Ld^3(Z~7&`Xgq!%+It-4k6futzZ(qP"
    b"Puvb#|I)t!P)h>@6aWAK2mk;8Apn^o?H|z#007M&0015U004Alb98erZ*y~FF)}hQadlyAX=Zs}V{db5Z7y(mm08<z8@UmE=T{(j"
    b"8hR;8qU}vqwM>;P(T)>aQi)o>&@9w&1{ATL+X5I$ESEkYpOP=gd-liD-N4*Pindv03&f?n(bv-;=lr(Jm|aPBCG+d)^nz)b$k0d@"
    b"tz`7Yu<$-qnXxQiE>)z$gq;pYqoc5l*_-!Q$NzkP!9ruCHABvMucy)?*OrC)z6iCE)%R6sR*70vUw=1wR*iGhTk1SzMQCvg^V2u*"
    b"wc29JMWORZ8dJ|~>Y<fsu~dodIWke60%s`}d8p%xn4fez61A2hm04M>et?OKJhM7ayezuRM3ftqR$Kltxt$Ey?e+EDfK7jUb8~xr"
    b"F_})q+YjgOrUSMpRT7Idk7Y8TvnG;Rs8#N$nJCm&q)N+*+?(^;X|LCd5>Orc2%=n|u7kE9{j(l}kFl~aY|MgylW~?0Loxs#u#?A^"
    b"lhH5z0Sox~r&DqJ?#+~qetvaS__bG;{Q=RaKLP)wVwp3QvAnQDzwhFbXiPU*)Sf=wbNoCDll&gE4_iOny!AULy9BQCO!oUdIv>j="
    b"6GCOm3K1BYEdAB!dSxMX&>wczhxx)ty_N&;iAav$hKZ5=<_PXsE2FH8K{2y=cO}Y`T#H4h#Zrf<gdHeLcMlrByIc$ES(6+CmcbU3"
    b"Vw2=y+!9+YX^H)1%y_I!k%Sx0a?KK%1#S8IY&>oz$(AiD_|ejqI;*FWC>}sW;Ke-GddVuAfG}U=1{NE7vmKuEwwOS0b~1;pS{0yY"
    b"W5E^8gR-lD==E8c#qe+AzM^O7{DCduF8CK6#l%}8x0wyYqL5kaiFLLCbCgvX(r}kVO~%-~7((_4x@RR={FxJ4rn!~FqO<{!Z@C!R"
    b")7z~m(gAx=v0V+=N~-&n1+A{720MvDJ<7!F@j*x6JC1hryJPWR+328&;m}@3-K(gT3}dO$8;W$OvRFO_3;sD9y?*^U<9+rM@o&v^"
    b"4nq>Mbl6k*iM?bmSm18Oj*r=>58vsoopXuGq+>aAB+fh~M}Q8@yPWVYn5Mqs*_k?1xOYx|q{ykl>|O>Z1Ckf_K*o64f7*7Kuj?=="
    b"<<RD0v9ZzwF9(b-)IHo3DbXTQ!}R&YejR(h&v?piCV(5Y&CoR~MZ(?ye!a*4J1GR|_Il`qS}vuQStJEkJh(v&SwFJ5-VB(0EMO?B"
    b"a0(+^LNx`QIW^!7UA~Fcy@Y}b7p;yAL6+16EvLm0W({?AOlSMU9Ktc+dI2g64O9;;!?Y{D<2%FcbMy^YnTJ?Hh2tE!W1xGp3P-Ph"
    b"=KbMHKKeD%h#U7B@Ag!^7XE;tT5bYB0cOCW5RgPH<fDvA8!i$#Mn5007Z9g9zt>RKX~y5KnnS%-Lr_hSgy|v<*$Z*zstaw-OADC*"
    b"wj!%xt&Y~(F#Q740ha&Fn(>`3C7MDREAlVx+Tu_Q+T#lZ+L@#1Cy&{Z=f*^$!ahUV^u)<(I7Dj&;Hw!FKmNOlxOeUaASoYD2zrK?"
    b"(oGN`k^rh4Tw2AURe5&2J{^sY33P~XeLBS5pm;DuEUbLA0eDp&tL%QvOS?S!8}IkM{s~cl*nFvU`T+OjXUu_x3&a;Hsu3H?w#wn="
    b"P_QgWp2AK*Qp4)&R=sCD0_hEG`uc<?0Z@7JUpW*KTjCPGy1o;)zg_VscVP%y(xQ`V=1I&uro}|S?`UHz4S=E$+=)rc;?hI4(8^N#"
    b"bY}Ht+wZ;EL4hT}24o3}g*4&a{{b$#qb`gG*tDISO_`wf8i+Xr02j<qEse*5xJM~!uVRN|DEtwo5F8&F_#eV1K%m&ii8Y@OcJk7`"
    b"kIdHNuP<KYz%N@Xoo8_RYI2PR6yOr#d^(-niOcu5Xe{8+^2`3y_pu-(?|gj#I3ksxzws|8C~=HKPz#Nv*5j5UrgxXuzukQ&3vg6)"
    b"<7E=woAEY8Zt4=b$BdKw0y3_s><y`!*7%%!xquyTVP~JAOEO?kiP`7msp}3^2Qa*o2(LrExvUaFP(Vgjk7J(690T~sr6v`Tut&}-"
    b"@O;-T8q0$)JNXOKQ48`ri<Cu`HL-IEkS6#+<EV7Nd1<$FVthD&UqCLFC+JR)01#VK^`ne3RcV=!%nYzT``>?E&|nM3`_EX&6FhAQ"
    b"p8DK$fFSg92MA{Q5n_KN&<s!aifO{kP@}K{msW-*tDIGR2p%A)f%d_bK2#`_1(bV0c@+>txR6Pos$o{95>rD!N(0XQ-O^v@7*E(8"
    b"-`R!~K<l-Akp13GzJBad@SOre^>)h_w6lf_(-~f5J|J=cdrrj33H|F_cb7p`{DDDLMP}U88s>9X!*|YE4PBE<!CPR&2~g3UaoQ<-"
    b"k)Q8M;DWV63UyFcH=ntQx$7a4BygOEgwp`6xaJ~(QX4c!pdkTP7{-kpH22Ls!y{;oL(qZ-8BnDVbA;T%@sL7WFh`MbXm>LU(Vhq="
    b"8*FleZ*wz+lwG1;_mB&W1X*GufW3HtoBIhqf9f4_GOiFt15|=OpZE59?JE%aBV?}u`*3kNVAs=2tcwxgcd+B0)Unq+Bmaf~yqm{`"
    b"?v@|$UJCBoeP6w9+_y<96~``<HNG|g%)%t<H|%SBvfL7+BX_Acwh(q}&vwV~J#=@I1VsWG1d$e?cR&sg8ZfqRJDwxjf0p}xVGl6I"
    b"1BW;_1iMUq{iJ1Zaw?&uW>+_N7#@t-W)k#(;9psYlq8S7@ZGdhwMVsx+ix88f_vwn1C<Bth8wS>&kaV|HdSygceXZxY418<?LDl#"
    b"6t3NCli6=J;0>^0t>lAS>u`26T_)YAr^JC_|09V5F~!LiG<5(PKt+O>tqY7ClfRFt`ld28rKW5}^Dt!rlt>E`r%&ycm!JwgjfyBN"
    b"090-HXq|^%1C0v@%@lMZEL_V7YAN%lSQ^?t|D%;mlI^S{<9n>lX_%=cwz1<qOgjhMOYOLNq-}xw8ozj&tq!Upf3QJ1oa9L?o5n!c"
    b"4cA5YCJ(vBMSZ`(5{yzppiuG_cudebW=6jT1O#jrCQOT@ZhAV`bjdKN4yY956`;##<wKHa?j%M0LMt=qI+j$`ZN>iCJK{l<eIGHH"
    b"2e))`3Q)L#2oW|<pgLil*}?*qE7l#LbH%0yyn!Z#qkq+x#1}lq-=4q!Ag*u4`>TuVk2fDCcN0X3&d}&qaF$LuAC-@hEG!GIrxUGn"
    b"Jz$>@Nciz>nPC+8Z~u}TKWg_Y^^n#G+XKzU!>fBpT&7E4Lj_yhb-S;QO(?LRK+4?X{Ei<Z^!W4N5hQSo3FuyRSRe}@63a4+5USBL"
    b"52i@U-tJAQ22J?1Q)gvD#4v$ymo{&KDK9$N5TDiPLcR9g8h|J~&2dYP&emlK2`G$E>CWotnk|`;Vf%Ri<>n76dpY9Hxpp#Cb&qei"
    b"jP3J{Tg@t;niDT_E2qj<R%j%y9!XpUr6fQpA}-Uy1djZGI*iPYNBCUIKWF>i271-Q>;|hB_Qd<kc%cEo9pq7y!o!U&+dfF|WvA`O"
    b"vy(bCx2%_E$p)*!^VXsm8})iUg+H($Oc#RmCLpD#ObG5@)bN)$?GiDKhv)hpTB*$5&`J<X13p|J+p!RF9tqKJog9WSlxlw@;8mv!"
    b"inN<Tj{U<N{(g7nnqM5^)0N4SwM2Zrl1VY<H!91ZXwlQu8sDVc!vtuXA7JND=npe{n<x0@O%DW%9RAz={nEWV9pYU-DE=_}EBR18"
    b"&7rGP)4>{Y2Y4PGHBNAZP5`_^a-%UsN3Oxqbt!qp=+?QADI-jLlt5Y`>`B3-`!)A4W6EtuKDTlF`3rn<Jo0zP>q1?ZHe82#9Pr8I"
    b"yU7&u`N#9C_ircDyQ;l^hC0?v-l64ga9wy|t31H&K3-0JCA^q^IxI63-R~s&>E^E|CnI+I?hW&mZ=1UN*^SuHA7o^LI-~=)i7*33"
    b"X7v?tLtR+?+%pi%6Q?9zsf3QwJ-}i9DDhX~ZA<u<UO-}!O*a6q)5)W<LG{e;c!Ki(4^T@31QY-O00;m803iT(_F<e18vp<fP5=NJ"
    b"0001VWpi|MFK=^mV=*!^FLHHmUt@1`X>BfWd96I#cH20T@A?W1`%E`!OSB|AwxenF8OL$bo^|Z3?Ib-%?d73JNMg*}@*>;q^}p=n"
    b"_IKpRwyFS-pl(i1Iwy%l5GWK1bw@#lVO*9m%ZtRjWfxah$E;`f`|Nbg@0lC>Y##VLVVBoutVpK3nDLC2u@C<zF=ron7KCn*WGwe)"
    b"+%H3(*@j`XT0xX1S;5?Fnz~ueTazq_n3seh_lh8ib0#|+CuLmlO!fEjx%xVD^H~^-#mE5q6iE_R<EB|srsD_I`E#Dc>U)xlF{xW1"
    b"05#%0JgP1kufCOWT0wyc`F-_Jj?*mhc%D}+57pO#N9iO8<+_R>;%b^GiIXCU1Ft3C!30hKv~<QvQaAu{Ty?#?xVUZuF0St&teh8$"
    b"Oc4-`!w5I?RcD`jiO(Gu$T#QCU6T27XvQZz<FUt`Fo-2Wx#wnu69ri{*Q=w;t2X=f<n-;YFz5Tz-%ie)_t5g`^!4?xZI&lx1`skg"
    b"$IVy+<MjMrC&$;P7w699+gGjDuP2u$Y)Eu99a@3oSa!zqB%E{8vT+S@(YpHZ>iy-#@yXSd^XBa6?G+5ENoyZpo*Z4DIOiA6r_=M-"
    b"7oS)#feo}{7brR$G9xYw#>1SmZVSk7<DS|<oC7zQT|m3YOhiM@#derM?CJ!-RMX5YIMAmE4a=%GgBZOB94=RtW}K)E{a{#H7I~Y^"
    b"fvqQj7~E=I9XqeiE?xoR#>98sgM)qF+wYF|ceyv7?00t$CcPK?{e#`zJ>NT+Ob!nB_l?%Y)$3~1e)q-U!NCD^-rw`~dM{q?dfkJ)"
    b"p5GtyzQ^6YL$`n6_Fuj<T5m4Sud87_-*<QWd%c6n-r@es{g;zN_weP|_xt<%z3!er0X+714-R~zb$N32;q2OZb9!?28VPI~8M2cz"
    b";e|Id+RX6M((xWVU^09XG|Koi!0mSKG7v9%0Yn1A#Xb<pEy~<M27?zZw)n?DUUSCfWYQQfxfAH=f~1E|8r;L?;hU-{n~oh6?Uhg$"
    b"=3jwQAKPYg*eUrXDU14Be<f649LFoN5c`F|;n)-Q*-5?d)=6Qj6W>Ym>TNMk9p5e7g|{mJW6#`;QXnh#BmpEc%zLY7&}fd6_z#{X"
    b")$0}D@1Uo{LpRNV6M-65tJU)Pgt(KGt^=AP0v&By0~#K|O8c<=AV55x2S7O+G`4A+pIo3~civt7`>OAt+5uQNV1=-u$|pF33Zo1("
    b"mlAY(WmT_W)gip19w2;Wp6!f-cn6zpe$S1nV}-Nc+slgmJsMEGu15fFph;;4JIG1Dm=*&7*jn|kUkw@*%-jH!#v6EZo)mAu$oMB&"
    b"mSpC{c#kLpm=DL7*ZX^#1q*T(1$iFCQ)%EH5z!~3UTwyUGK<*=)ehoiwKYUs;DIC$?oI2426#z438rPn{S`a%@#OOK?CAR9lEkrE"
    b"yqHQ&Q$x5xY7qVFHcO)lX-KkOcAkbop?A}mhE&=(OvWba(Kh4vDVSsEBWQ<A54e(!CDSr~0J%0RR*@Fj&S!292#J8$W5{C@2U<_R"
    b"cMVu1S}DM2o1j_tjNkjgl;;Js{cTvys4*99)JHcgx!R!*vFawh5@DU#BVmTz`qZQpP9>MAwD|<IhAGCi!FJ|F5WDDj$fagrO*21-"
    b")i&v(MpSy(5(GubR+N~A59thtj>JY!fOlNq2aOAs13R)HW;`w<jt0n-Q;i0l-i^kjlGsFI8;uiC%EZy5-r&X-*4{MS+zSFUUz${i"
    b"UW48Z5_D_~4CLl&8?dpri%s}A>Qb-6>Uo!*yGz;z`9CfQ5xMQuy*Jps0S+ApQ-dJObz=9tjO2`eXZ;uZE9FnyR^v3DyJ6rnbX__U"
    b"4(u>_oM0>&?wBTPg37j=rl9-<GJ8lu<S5gscoNqwx)OeX2;!z_j{Qr3kO}SsVs*uz-kUeZ1|HN|uz?`XH!WroPmQl^GJ;OQ??JkM"
    b"j}7~C64aP&Gi(EaL-7CwGgKR^xE7c&1<%?I!NEhn$Q+lzOk}a!HFM#{I6QX8*qWrsUobT&A;es6fK;13_VZBhkB_|<NSkUL^#fKl"
    b"4bnoN3~Lib)b<_02aGK;H_pNMOG+e@3HTf6dFXTg$U54iWsifx5d?(&=&&9Q&4WKUYv4-#JPZtK-9x<;!o4=@x7i+913B~GMGt7u"
    b"5r926O(4b3^p@td@JS4MMhWG>Ip84jYRw3l3CKC?-al$H4ep<qTVSKytU>qiUTG=VOB+Lk4F30SQFGA73X|>Tw@5ZZ(mZ5a0@Ip2"
    b"XrikfLnHl3V_bwxjAtsr+?H!=6Pz|Pi8t6UzX;&sC4m2tW?nLFU0tmr6OtiV1HFP$;V!{Tt_})tRCgUO1RY*^o5b3c7M5+e|1g&~"
    b"3(|aKoL=KN<HoMu3xiq+UqdyLCB-P9d;j94)Clf8SnkrJE}rayiWT~tL-?u)Opw9+BY$CgO<>vCq#i)TeO&WyHReYE-0KSSiv#fm"
    b"q5!bykzQZ}cAV(6eKZ7Fz)%-i5*h;nNKRrv-Y02c=LNigmZo=Tkk1GdO?eR@UqGkF?tsBMdjph=-2vNsqO~Lb)|1>1@SuTJox33R"
    b"lRMLg$j$?&<Dm_Kec^_AQ-O%K!6JiHWV;KB8LNTRp_fa-VnZZvST?Y3Y{vW!P1eu=8{*~|v~f48A&c+<sSFm#%#yp2fzpCb_l-r?"
    b"71~hl0i^vp@QO=dNl@tmj<xJK;}Qr=B{;?ni4M&qT-@$`zu)b8s1~bPC6^mu@p`b)KZ{PgUOfd+FheaDx%Z|(8=Z@ZTZYB3i)y|P"
    b"LO>xke2QQjzNlzhsJkLbajk;BBRw*^5&CJ1?H)i-*=l;6Fmam(lP@R``B^}#*iY?q5S1ai9^ip{Wg*PP1Y(;R`HO8P!hHEamPTU+"
    b"flQl4z&hy9%#~&Nfn8m^Wg-k?V-A}<&4Eo=G2;w8-=cH$`j`Pp3h09vAY8#oKymmBY%!I9&_2hoe<dY@Ky46^>yPgby4}9bjz0ES"
    b"nFCM2gnit3d@Ec*KLdm^yV9#tWyqnr&KQwq=<UJQ!)LdTWQ$0ghZKrcc?E&e^(nhLJGtt2_m9~%8IK;w(??2vy#kK83w&VsV<E1L"
    b"!fRo71uhs0!qf|zYz114-U7$n3E?Q-pj~xkj%=vXW2SO<bKo>xc@gXB4J*V_vI9CPumegcjk|_FQWlfWp^#7LR12qIA+kN-2D+F|"
    b"Ah!#4p{eBzY^vVbsq3j1WsDDg9odm1HDon+%JfY>0-qKTPI908cRS)yJxXSbn(3qWv=$1;YH*fF4AmSj8!D>EXTj-~Wc3w#Wcd#c"
    b")1=30*8~C)Gqz)%Bzf*RY6-(fT1XumK7n@mnwij%9A0N7M^s^phWesU-=9!(QWh)Qd6o@f7r$yE50ogP57e6G!^LD>t@?`Wq3PkH"
    b"Vph?P!a(3OSeiF-vs<3E*_NA;h~PLGsV?hplvC<Yk}6VL#$e@IDuM99ESP@;soBVc!OprVT9q~?qI0qB(31#jSt~&T-K0x}NG|u`"
    b"VH3Zz(~l>@q$rtK_97be7CwE(qXg_bdRGr*P;@+34-~l`q8<uZ5{8W^L5JAJWvl}eQWB<-%pDQPJeY!#cBscqCCPfLzC2xhF8<N@"
    b"A&{XFxYUnw2~X^ipgloMWPQc>37C?Z`TSPAxjcIJO?yE)z0GDkn9hLq30RiUeUK@+uiF(O(Ij&tZZ@@Un(=wS@9Z><46Bh&X>Xp_"
    b"`f7?A-M^TC@7|qWtdTTL=WnKIMHGJT&D?m(O>2`JRI#lLgc>9t4R&u<k6sLZVI&Q}Yz6vr^su*P@RBNPs+2TDiTuit9MN78i?0L^"
    b"6ya&X%sS3&vrDk=;Ox>9SzqY19yw+1C&uyn4+0mECH#15t0?ucLgr~P9)&Ogz&{!5H?C5CVkVKdu-5i(vKd4)`MT{Ue+{JIcFm5|"
    b"Ue5>=#rh?Hle|5Yq4DA$KfnkiBkx)|SXGSJ1F`E;pt@(V|5?$YFFHVsw`YBeP9uH+jix3CK~Z0S0Yv+UQcr%rvdh;<+%p+e;r(Hz"
    b"gibwx2ZZ$nOPHcRQcpDrK+%T_ve7i{EBE+$E|5XPu<Cl}g6T)bM;E5oZDezWQE$sZZNc<yVd8U2$e236*su{1s8vg)9U}LZJIVMn"
    b"tUou!qN{uZO#rUDnSs`ZI2hJzW@DpFA>`%^f+}DK_LDjKub+O;evfaqf439sCvcP{7&Qf+(BgR~I*y?!%^LI?e<sV@W}lNWU=FLD"
    b"BIm07Iv4@+n1=N!F{R4;dtI3fy2Y0x1HWKSu5)Y<RLz0J)(O7*h>m8j-v`SKdu&Iy#*GYR{)6+By*>ZH-T|1Oa+EG`#=&2U+(IS+"
    b"nCoRQp3NX`1B^Wv9AOd2@OTa=JZ^2(M;0*I*|BqUc4iEiacn%*fd=Y}XQBy3szy|SG!!{n($ovNV{M3(GgI?&Lx`jLUPP1>qt~7p"
    b"ixUyb#8O9Vr9#uEQ_`nL9khjJAE@y5%b)R=KV>e?FEMWT@_#_g<Lzw*AxwRi)HpMuWlA2=QVI2nvNEoD$eVHRw)Xr{J~RX?_g))*"
    b"b^ZF{!}VHcUr8A-S^HUUe|g=zu<p}%4&j-Lr2sxe<tST4POJX%zlwbNn$ysYn{gU0akPbOjr`m3vxg2e5sP<-Ju&IBCZcIQ7m}?Z"
    b"2(t1J{<SL-VA`hJuH~?!%c1q$L|+>zN!3HnjHZc@C{l|O$I`RVNS;hf$V?*YCrium1|fR=HTgapO2Jgrqpw0qb@GSU8wyn>Rf5Kc"
    b"1Wk|XV6>ysTDl|@98_b&HU#;M&N7?m>5Kwy2|*A7g8X52cj$yr62W?s%wtieKv7EM2^Pk#Iuh?LjY3CMV_T8_sMQkacG5z$&P9Mr"
    b"c?2TPH;P@wWv%ZEv=K`QdO;l$?sm@kt*LF7)q2*Yy_*603{}Z$$6?7TQ%q^C^Z!Nn4W2XkA$n~ORyz3a#glMNluch?!-h8j=1eA>"
    b"#L5>qu@MFk$5%b+tYUS~9~fqhSrUVDj~g3uu=jMTE6Iem5~G{E2*QwZ(pU(9iAUt7%`{P&u=TX55EWlW1Mz8R=!BSKGD={adN*q!"
    b"Xk1WHXq%2dE8k?*u$bSWIVanQ85{b7XK1UuB=(~cE<AryBEN~T@i-cWK)?$Ic#_LwYn;T=>Jy&Ukq@xj5bVhLZQ-5aF~a)Tf{qL2"
    b"Nd~4!fG%o0xJ<eVYHe5xL18}&FoTT}{fypwBv4N~j|8e#du=(#7VCApY-dMIwH~SUZvS^90ti@N2YC<7%Teadg1I~83_Rp7fBJ$0"
    b"(H#f_9_NPjyofxXIM@^+Ziv}eMimiweO<fvqRlp&eQRT|uBo$Y0r=!T1xLsqY~mx`y@x1J&AfRdm-J_ILS>!6kFyw6Gge9ejRBlQ"
    b"sj1^PYb@3GHXzL_Vjh}aMm%LI4&S6AmqE`~9q|mwE>{PNs(CdRRD9OMum&9LU=nzOg*nz|e)$ut<|=*@H99$#B&#x@BGfB+;IYC`"
    b"bolT50dqHLDJwkbjJPhlUFa=}r=X8&#(Z9o?&O{$Ue({6B1!FhE;1^Z^p~YdOJnifl*gFXNV4YBA`Ci0LZ5F(gGkX$OI6a<1xo^r"
    b"Hj_1~R)vT>xo-BZ;kB76P*tTYUZ{wSg)-7$jdpv3?hO-Xx{fFa#nb7wQP&TOxolCep}`TQNZ(pzBePf<9J$Fqu>UN<?*UbU`M4A|"
    b"5rT{WEP3Ds1vq{XoVYnAs{tAqI5)g=A9D6jbIY=|BEOh(A4amdn+0_AqzEPpctno2S`=n?!0zhHYS+}s_;dq>q+)4Qq-h&kmn>re"
    b"q&IUj2ZS2Sn~ZkF0L`;7#h&UQU_~J)^}yf&9rYqJQ450l2J1`*&7!CV%Vc`09D@8&Jl*SD?6OYef}S5@P176{<?D}U&h_cL6X*Ei"
    b"{QBg#YeVkD+v8(ZKiS)79&7}UU=!f8jAa2h*6#U(0j8P2kE)J)sm=^7Q@?AglUMMu@OlBM7IE$y^MEcIP(L;S$GOa~IniQlOl$;^"
    b"0G`2ypf9J+g;7(fb(tfhb4)(Afd=wXEcl6a0KefhF1NRP2dp!RlTKJ9#?6XkLTim(X6qnN0MgJc0UX9<XRlQsLwj@6*i4(>W05oB"
    b"+VMOQ&SCv*o3;f%wm}EO61U%;oS$5t9y^yu?~K(k2MmSKa$16|#(}-VZnx9#_6`V2^#l`c&(}i$oz#I1DMNzMNHq!U-uXcW-^`j*"
    b"$Da*LPgJb|tw*n)fa((vmT(OsTiRBxgLi6xA8ewAM=Y?4AC{K6O<Ytzc>OGjTP9W7VzH?XgWP9qq*9d1lzaz}<(mg4d{x1b)s}|n"
    b"S%gu0>1(Ac5lVT0-bk_so2qf11GM@s1>m$3rjZksVIl1Q_dsjj%-C_m0`nD_8&UQAxSTj+K6B?ml6}K02!7^=4rqbUnfXz$Q$&95"
    b"-~m*;0$rU#dJgs5CTx!N(zG#H$~Oi_L)H+IRZh`j)tOKVviKFGjR0sq_IG7pzcI(EQkP$oW>tN^KGV7;A@kSdL>tM^)_3OinxWXY"
    b"9svl;1P*$Jr;8$HHW!olsPfm6d7*QCg#$fm0eRJJi1jxiYOhG}C*bOr9$4-;(T<JWf;|f83sv``QAP)Jv&!Sp5+u#KvmlG^KnHB7"
    b"F`MU(Dl5g4V?A~l16R+`TgPj9$P^ALPb~d2@fr(?6kQA4QH3{Ikb857hS}-EopQoJU!xde^T-GjaQ!P<rloOXDl99SLbDx2U_wD*"
    b"O%icwqb{U!FpspkUiz4`SEuLT$Fh1DJLd^Gy3iL)w1>5!++!hUSh`VW044<`X)8KYp;4PT=*#IB^vsH4R(%$ut|Z#m951%P*1T2("
    b"H^I_Og8QLCR;FXnUJR@KkUCl<N?~xlEGnT=SAX!8g%qE-G|Zv5Hn4%w9MEv3k&svsM{l%ak-CU#3BFqEbeuP#Yl9kdh<5$VW#tLt"
    b"LT%mpGRbCz<X07jt<ouC<<AvYin2ed2Bol+Dw;s<9!1s+uZ>dLT@jM*k>;SVI7l4)C#p(8BvZ#v=x`BwgtER=Fm82Cu4_?s%<{WF"
    b"y;L>SJqK%(Y1SoJ+GV;fCJg&a5SK6UQAezl?snG@a}mbM>xC<@UvpuRt<7vL0@!#buOdmDIOwHdG*Ok1g6oQHqTZ;km|jDr)(Sip"
    b"2W?ukael$B{(XLINbi$aA@qD(-b@<xq{ERvMB^l^G91m@!OapS@{yVyMA^2`KGQL-m#+CN-90w(KUw#`6$rOBXw%)E=Itj?b3AXR"
    b"*r;$2o3W=v*QT<WTwUw|MNb#3OsW%W(_Nz;4Rml2ytc%g@;x+QySx-`0_yS--WX^{kVN^KHbm6(3Sc>Ee9`dBkR7UX^fMqJ#+NV%"
    b"R7Viv_i^ZYw<6-Dhz+ZaL<uxjapm{|OMR1ACKfXAOfdW6(j^BFQZUYh)To0=X}p$g4Q?#tDEuxQ4Ve^i1WHx0__8qn@(b(rk-zr3"
    b"FJFjkgG;xnhSlK?o+=^(iGm(gvWqQJv*1@vec+?n(kr<dMSnnxN&>(XgOZH#{#i9ZQyx@@2WymDOlw?N8g^-rh^}{%tPw<M-tZnQ"
    b"9aQObSiBuu2|cB0s?G})_OiGhoi7D;i}f7PO!$v{T-9Ee)yulDgbqm`tF;<P31c9YxuJXrC!e|f7yEdnqv1r14DjdG%Nu<FsdNx#"
    b"(&sQv>`ZNV4BXUWJzNbY)-}zMe$qjZ*(RmZ2AZ=~gKsz&^)%XjPiRn9wsECX)ztq@SBMqiv?*Y967dDa)vgNElMEvFpnz`5ZX3k3"
    b"&>#)CA+{76#1{>|R<5U;dF-k^%1hXQegNZ%QR#w>;#r;K&?s3Ey2x*ctbU0G@2Cu(y;q|_l~<ywtM?Q=0EjhLr6j#{2n$ME>SQTn"
    b";ubpSRsgAs-um%)9UnCy3>b|j#t))0chKGc?a7cz@@B2tyjc&IN?S$IFiAFWszZ_v6X_DK(*|!ki1i@)3!10q6OMA?C7?rTxg@Tl"
    b"0fv$A>wF=~a2+bq%_Uq>u$!+cYL(S`Yaux3Yh!u80;P&~zXc@iI{0u9ykkifCO_%tR<^~Dt^9*Y2E`jOEDhrP9{?=E!yQH(0?*24"
    b"Q76k|4x7X=gT5oL&uR0~4~aN*e-p_EbG`w-<n*%)ITA%!4KYHvolQ?cM5p*8D~6@tbj23iFQXKEaMF)hed|LkG3>9p^ePh*&0;?s"
    b"RtJ&V(bD%tj&*bs-NJWMUNMnb1W+{iI}o=+BE&aFQ8L!-5LG%5M0Si7u~QvYs07f`;aMH_XltYs0qibr>u5oZG(dl0s9j&LeNYvi"
    b">yGHKs#@Fb$6GKZq!?}iDk%iQPgP?g&|5MK>ooI|#w!?imHABE%h1__3VsCSkzm#vAx?c@8F=M5m?v=@@<$veazV{FvV@&}cqkK<"
    b";q=`;%BJ9##>IPj18yyZQ9+963?1-(Jjb!Lk+$pmjw^?lhT1mZ=;9&e!}qSJ;SbZHadHo<5@%R*`t>BrSRplusld>or$sWJmt&Dv"
    b"S4ZY6CsSLwYO;&TB=7>z1vFL1Eq%%~z*hY0^mr4{iYrz@J?D2C50a0bOmh)0Vd=?6bUU5u$7KjGRqzYA$5f;~E`4y?Z1!4QmSnqo"
    b";vPOS4&5qivoa2YC_p;VO|p%%k>iDV!6X38hGyl83ImTH${Vrj8=CZLBV3xf%>;`M!PbLL1+FczQ7q?F8Y!tQs(Xpk5-&aioRSV7"
    b"+4U_G{=nu5=XpoSV}o*PT^Ze<p!=lSGJ5MX5)m)lxtk3Qx^j9|Vg2z+-ILFFD9-jEYWejFlY6v=hZsJJz^g2dL|fk1lGxJ+;;;QE"
    b"2tL_j_Zvn}1-L!oS>r`py(|74fp~-eG({t3;v$Kr_=-hkjy4Yd7I)wy<5&cWll0_II&>>a7xe2KG@BCI`e&)c%@SJ)*wTyIZd7j?"
    b"OGOsZ5@cA1flZFsdhwG|p<Bk@thJCGym|mF5S@UFYl;pgX!17OB81xw>VWihWsA_;^tI0VsX%7|EZWaC;CA;EtvAE{e^5&U1QY-O"
    b"00;m803iS}1*a(X2LJ$N5dZ)r0001VWpi|MFK=^mV=*!^FLHHmUuj}xcwb^~Z**U9a&KZ~E^v9BSnG4*I1>NPU!l`|7<&gCn>>K*"
    b"@gbX#8TK|I8<?58%jI0MEQ2<FttFGNsrlcpTYdmZW~S<>3fNMs-~H=WD5d9FlCwe(y%HpgBFQC-$utm8<aY5JVQFY~u0=MR&(DcW"
    b"wJ7pJz&Bx<M6ytte3)NO3FBNS<xomH9hu}=p$RLNz*>n;RAdRsnO?;*Aob=Ayf%cHYMu(wK9y;{X<pPS7EkR<8RSKV(wY@5l01^J"
    b"=yX0#ZYN}Hm|MP&Yrbzgg-}_%7MAUxsj2SV&SncBL+W}--Ff$&`Rvo}`NTh;U0qEVb0B!`5cp7so)RjCt{b_d<4}l`(eV*G97ZR{"
    b"{lE=EcL*!qv0#Dcx{P+KLoz>*;70#XwNZF}Fyd~=2CnCwutVm#d;s4^eB=QaG4vP@4<kNeqqokRCuG8-qoY0#27_=k8V=oXDBOM&"
    b"4#ZF#9}Na<G#rhBp%)&%$)u2quX|yzL{46W2Cx(F<dAdb4oAm_QU7G%c~JnY0&jHUvBA+Hs`Ite>4YMJ;IPp6R0(aBxzezZ*r!Gk"
    b"hi5Ib)Q@7eRN%U8l$`V1$=PD!U(ft6)9Z`b7a}7Fxs$R)knxz%R8t~iC5UTSMOk5zrAx$9F1Qw<&$A?v8nTb<hsco-dS%r*REOgb"
    b"a&t@?{m6k~))LgL_7vnR!5{pr)Oo3`JGzvbb_wmB!#6OoDxNkh6=K~pDUJIdCubM*zT0yC;YW)nJzf;0=(g@M-Wu;a&vrnl%q_d+"
    b"9Lgx#*BGkfyNcoov(-zp9*FI27yc}z(5?Pv>Bm+W4~;JwMCk|0w~QdjwXgp+eicawF=_;rsmmheStw5TG$@#aeE7`bQcQ{>1JmfI"
    b"v|&=glgi413$UAMfmrlhS^t$*DqzO%r@?+jcAAI)k!6UH0=HL>j^;5%*noUTk~$P>lL8hhiF|R{QF$!2MOoOE1yM5b*P@VdwglgL"
    b"_MLlQoi*Cx$wD}hOhXpORzd%}bJqNl|IFW$`M>6i$(8?kay$KP_JQ1-Ej|(pHf)S@qeK@uT~(TauVax~wGf;9gB-c&<9gw)=iOrz"
    b"D*F(_mxYO$qt<lm_*YJU<@4XsPg^$_g+cS$<$ou?m#omGA~oPDC_Vnbmhiwzoh2ZXgWVg4d`1^B4JxKWgo=cM$E?yx)w}`$Kp?PP"
    b"#3BKNHk%~L!V<g%O$kEY!2e1l&aRgo1<Tfh*o<SA1R)~`HK!!aw0Uww8mdPLErR;_!xEifHx?|Q*@Yq~mn2~dx*TW@N~}a20{Sqn"
    b"<ys&N=@pm{#TW>Od{R~Slp%DWii-k$Wh!DM&11%~wHlf=hz6rC&M&8zGt*tsukRGe9#gUuDY%6b&Y;}L?b(&{B6aSt$W4pGTm^By"
    b"Q56y=%8V752raA@I`$z;3wD6}{<@DOFYDakF0!pl08iTnf(;+gzZPGmaaFITxVp_w-5q!}NVJWii_<~!2uoc8)lg&f-bqspZ}gOH"
    b"!>+;-h?K987-s^+J|7|7LbXjN2XE*si`79YvP>!Nn@;DOV@|$#Y{JX)61bS<I~r#o8L7Q~--jJ~Z#4?n)QEX`2IT^WfWQbYA+WIp"
    b"ecpFnw@WPd34Y<#JL%eOEpAWVQN*WG(W?G_flm0(o7wbw@v7`@k#o|b-OWa?Al*f}ggk-(WqA%oSl0w*k{P<Tf=<cvj?{NSobd;M"
    b"TkxjJ(s%a_Di$p9mHbO=-EjE@?T2LZ=hJ^rXcgwR>Va&dg|g86poG4|lDpG}$-Pb9zu13BA(3|}3_Gl~c1Uv;0?U>an+sWhl&siT"
    b"Fi}SGX-w<*^$@3epjQu4nnAHAxyd0X%K_!+6TqOrrXkbin3g)~4J$h6;9IvU4tQeH#!Q32W80gcRVmzQXdr>ik`u_3?o&CB1q>Pf"
    b"zL{pn-kT|~mZ3s_GNWqU8DPi}=~@;5v`a{DY5@IgF}uaKyKW#5veR^7&Z}-Lo<#K!lrj$Ko2{9?hmwQLc>iH?4NT85fZw3({ej&2"
    b"hUFKS1|p_eTnT`z>Q#V>?=PFfxA^t0LRr)k$BqND;16mHnNmoL9Z1;%5$wOk@~0XODwZw2p*lg9X}`i*p6ArQ--dU87^*|ittXXg"
    b"%2GOnlo-RGc@{-6-Z?g3T+BW#x&+G($-JR!?-XU?hh>uQCrJRy`#JJ*CVTCagU_!VYuDqN$)f7Hk!OE<6#M@zJKQl0dRPfJym4z`"
    b"HRe?Ly*ItplsnVg{)~nL9OQ7i#JrcLXGlOq)+K?BjYFhmBEVu{{RPu(#cey&+ooADWFOrBX!dLGqX(o0#$O=eNg`E(o(Ay4@uyYD"
    b"{#wD(&-Dcr?zPZf6nSnb?oNj-CgLZDMUAj~HlM$74Q|AOAXO&cM!T<Ix72VH-oi>pqX;o-{!CuB--tdVFBmj(^|digrjQUNH?t7Y"
    b"+3qFVV39++X7a-5+t7T$jlPfF+V@T0_x*&))c5NaW9}<>BWkYW&RMZ6aiY30J60$lVP%f;#=akB9InheCmkG7S$)K!O^*g8^d=YM"
    b"8*@{G0Vy9-^Dlz6=k)u{bdIQ)3bh^D%b=d%=yzl^efUioO>m5y9xK7m(`y`df1RFxk7+fLzv6c-9<j9;kJiWG42~u>7xROBn(}A{"
    b"9b9s@(~f!Fjy&cS=bq0008mQ<1QY-O00;m803iVUP-zBp1pok(3jhEc0001VWpi|MFK=^mV=*!^FLPsIa&%v9X>w&QaCv=JZExE)"
    b"5dQ98abU4QN@Ufs6E6$m0ZHmM8HzNhgRDgx5VS?xY$Z`3>9=M1@4KTU%MO+autoBY&z+8U&yg`UTo>9naB~TXbkbxhSJtTseEx7b"
    b"f{9MGfw3?a7FH%O-gwPVqtO){#oaDkJRHGT=978M7;Cju=Fx<i6}U&%^NC&7!@02YRE_KD53BRm)aVQf;Ya|L;0~v))?YX8?yn=b"
    b"9^QPozK`JU=F9LSzZ<~-dZ)(`bo=;s)IZ@To!?s*SNAs$L;fX#YV>tGs$i;FiG~;_eS|=SUblmT?s4mSRI5IW_{W>uAzA94MsV7?"
    b"y!cF$ptFAOp9soPr$eJor(UB`xkm3=uhXgZ>a~u4!q(00pF?!((=Eq<mj-&>-}>+Rq|`gPyzCFdR;!iBDOkNQ6UmLRcuv96ay^||"
    b">B6%X;G?FHYX==TAHY@y=ioo6RH4TRWhFd_bRmbvXcMr95md_A!aA5L2P@^~DhHiQNL4Ob=(k&u6{)o7<apzxFh*>GQX(c!EhPyU"
    b"i+^a92WB>oo#v!ygI)w|tY$2P0|<7H1m3=dROSH%Hw<BlxrQ47P5Tv(O%7Bh5eX6Ma}MFKHhj1v4oc+qR<9X)Nm#;;Q<4AN!!4y="
    b"NRDjC4I}cI49bKFn;`nKpg?%%F!FWAQSdhy^zHocMbgO>qwj5R!N}OUF;=?K*rI1nw$|{+0O}0g6E8^|Z0c`7qig)=CPCnrIw}WM"
    b"DTRc!&GBmA9_Aak(pZUBISF=?Pe56)63^Tr4I~Sr@)<0pL8cI?SBT*rnZd0zs6>kN1(=mc2!5|#xMJZfa)bmUoxlht;4~zLPLkLK"
    b"t-AKbyDP|aBGY&esmj4vuAR)2pgf3gy@T}`{tkPO;eTq2q9E;n;z-pI!aqQh^K&@z<E0;WtK2}h7ACJ!qrwQID%q-Hl%6+vri=^{"
    b"{F^v!HW9q6%B?8Qe&RU5D9GH|!M$0?2tkl*x&AqLFEB6msw`@X>b1J}>Wy)D3yj?1RC`5{u`pg4Jie+3n|xz;{qOnHZcRMH(_WfB"
    b"f6u!oC*N}xBemlp1Ut2Mu%FQ$wseJ9;}w5wj4c2i(s&L5Td@doxuW73FdTa$m{0>I>_jQ#31O=|Y3jg#i@|UpQu$#fD0L!VhGp*("
    b"XnDZU^YF#SYKvY40dp#oys&7Q8NN8B_pEx4tM`Obnj_4sI5r3r@z*g%r0z>meR|*2<Iec-Xm8ftoAn;ySIok_yxn_<A5_B+*hh#m"
    b"o3uO*U(1A;y6ZL#9M()gD{->O3L89aO){0RGhn&Y+S*B*&Z|v5zr8%7SZJeWDklvL3Kl5VJS~?V@Io4;6AI^96Nd)c$U+LYr?pQ-"
    b"d*NeFJCXA0<7gN64XE0*gG<Y$!qkY2H0nzN+g1oK)EWsFW!ohZE33xn_(~;ij<UTwLSvv-n@csDyGCzormRP9=c0SkM|pL#iOYrU"
    b"0mXB<PSi|V7lb?Tp1HU-2|{4NasRg|d-JrU#(dW4e|cv9;QhRAh>tt_?F4Iy&g52`Or+{>WKp_7h&+K*&+r0wHTrsc<v|1>Nvm<m"
    b"zr>s-N7D8eyd{#gt{8@u@Xrz2OOT}oT`GGjrri=<xM};8(VYbQ9_Kj*pL3#B#(9Qp&N(ZK*53fBVC&mpd|_sb41w>wBuJ#47*#l>"
    b"^8x3Ho^T%S?2JW{a8Ydu*fzV-8@DOsfNqEp%w<{(*sWYugwZfA`ya4&duiKcM$~XB$K;sIwVFsf*looTUW}(=k-EWA1Q~X$r9g`D"
    b"IXkLsATYJy%9MYRF<V`ac6$Xa$2$$f&v!WeUr<W}1QY-O00;m803iV8yNxGn1^@t*6#xJu0001VWpi|MFK=^mV=*!^FLY&dbYEj{"
    b"ZE#_7WnW@%VRB?HaCx;@OLN;c5WeeIU~r-mniUmGlgW%vZhG#dX)m@01Cfw~n6Ch!B~8Zvy}JNGQq;q8(#qC@0Cw^1?#JB)DW!ky"
    b"3$qbMCS)adrdC3eRjCM!k%U(`K$0@AxZ<W%A<@GA6lA5!oGeSOQX-yZDvCrzl+w{i=2fW-N%XV-x#4<~$)&&irpsbv#Vc-bf;1C<"
    b"!lj!qBCl356Mp8az;CYhze^<&0J8VW>OvYLv>7=;2URc!%tLX5VLPk$`LfJdCX3#nd9Ip~R3v387*C9R7HnIpbTk^JVnwPt(}JmT"
    b"s{<|91<yiK2_?%kBwLx94JxY(6A~vn{xl-+LU+m{6+8GOiWh4U*k#Q$zO><h^R8L;uF={~@1@9664+G`f@bSxlas5+dymMkj>%0c"
    b";jGyzX#{J69AGR$g0?ldw$f~Dgrc$%ML@SSB!$?bi|!~L6RrWa5<KtBuo@NE0l|;lMc~$q2Wy(yavKEH$Xu{WgL>+~;;&3Ri;RxX"
    b"%0UDmv?2{GVl*kqxYp#}nR9Q0DuHQVfgC#UG>P!?o@*Z)^n(`W?<&wDTlFH6dZK|f$LtF_TqqauG`-IRFX}321*61`43?_0#7HC8"
    b"dut1xi@`!i;k%yHZ-m;x2;58C#lYXZEMVcoyB<F&(s_eUjVF^yNIt?lj^Sf64qMUgbtL+XqSJ|$jc52dL)k@#QRWzExB2_Q=9nY0"
    b"Ok@s$6`#X<dLF<D7_E{6Eb|u2Th*k(WBD-iVB)?-t=FyOdFxD`>bF{U-r1<^%@$r(ciPgQ(5BW)%@VyYl52@{1+`Lcc#=I?jn>fH"
    b"Q-R2Z;kXjQ@Pq2IR*9gW2;D$<wvetdM^wp@DJVW#mIcnm(MKH4A$j8^e~#$|h?FPaYmhY{&18xa+SkIHrWW2n?!M{D-;GW-BIg&i"
    b"$^tT8or}VtM$9>08Dd*Wl_PwXR5jBZKAp`iR0>IdetStTWJy`9nJF^?H6($IS>+%KuA?Gd3s%FJGF%pBkI58gE@<;^WLqdX<<?0&"
    b"xX{9Df!>unxM`HAz#+zYIKJ#oTP|(lMs2A~OoT=GN$hoSnJNROb;+yCMZLSOy=TVA!k2zZsxyvQEomyK2Y}<Ns>P5M_KT%*Ee(f0"
    b"piG|p!ZSF#z#Rt-cw_i7JMYVLI;EM<;}78CwbW457(&cI_Qy%zzns-$O0Ys(L8yU-^=>leIthmfZ#TE1tW8xLRt;CoUS19hZrdIl"
    b"R3Rjswp9rGi(YX*T$YqD8DYCe$F6WQBX%ahktnV63fm|jGOXdgBIo?6Y2mEGkl27bpyN-M5L%(|D3!k_8Mrt&N|cEW{egZ+mp&tn"
    b"$EQ=$18w&7WLN;-nkF}LLp?MR^gk(E?jaQf<8ibRJK!Cpg`j6JrU?gzC2i-zkid)=Da)nKxk)y|CdHxZoHZM^C0avHKwbw;m)ixX"
    b"@1*e1zVU<4Hg;FK7@ys7-c7;Dq0Wq}n%8f23h*DmW)V1juRw7EpTE~UYXv~Jl8L5^hhC6-G>37x&kUyv4DuidN_>NsjBQm3dv@7+"
    b"Ba$aw=QbK`m0+cU3{t!`DjkhZRRiP_UAolLF&%sHp21(Z)Ixs|Yq1Od;aM#{D}|>ss-cf;&MztP>S+&L(=q;RfUdyK2iRY~b?D@0"
    b"&Gm8lUo32z4vVmjIej}wUu*q&`q#i7(zR*#Fy6|NGle`S3uG`HTkVLeC6@8}Bvt$O(DBhXnCzg8*-HCHv8ffC&U*a6+GkD^!3PWF"
    b"&|jxETSBdMf0KSjS_y>@CWfb|cH;0P)eZNG72SpV5W15vorGx|rqjn_62>8z70%)*e9!Uy2qmsNku}dv2D>6sJvh6$l}Gy>?uGlr"
    b"lj(<}jfRAEk2PK|PJY|-mFZkk?>{;TT7QM!kZZELV@#W^Q@OHQ9Ah;m<>M*KVVDCx1u;_b=stj!2Z98Nnis`cy8l;%P~kdUVr-BF"
    b"lW_7_#9?!B4G{qBH8kjUxxGcko!jNW<xyS1mk7`yheWu0D+yjX-g%dICz4Dr?`|(}$3J2FCE|E;K&7iPp|O?KkR>`8O<8}vP2f8w"
    b"Fx^-y06Pjk#6U0jpI+B!@ZyAuS%imo{D>F$U`nnCWB7oFF>(jBgh4MO3&yA;X8ULgN8#4{7f?$B1QY-O00;m803iV6Kze;Z2LJ$P"
    b"761Sw0001VWpi|MFK=^mV=*!^FLY&dbYF9HZ)0m;W@&P5cVTj6E^v9RSX*!7x)FZ&uORp&0bU(TxtyE@Tr?M_P1}<!>}>lGxP&ax"
    b"4jW0-A*nd-ukQ>g*^-jjUUUttvl3^9GsADb8Jbc$<txRt7P27mDi(z{#5{9i){@BOQY0eI$ir-QO|G*T#1aw)QS>FQQUZ_M=zvl>"
    b"7>K--$`GjsOC@ts#^yN_3sS%S29J%1s)};cJZPh;#5f(ZDY<SmX7D%T_i@g387I7vuL@xd*QR;?FKjXxTutt;|4PQrbO7HB_xHfK"
    b"hdX<WEk(u|^8<)fX0P1ygECgUF#0K)lV1omQfB&>f=j7&!j#a-D_ig)c@E0Wn)?3WayFYh&R`Fz175reC5vFijYsb%511VmMiH|@"
    b"?B;Gt{lV4UJxEh)ugO@j5Ct9l?e6;h%6~)xSsWyoWAZ3+uC6Nm2$5>9i8;W>>sWLD>wv%~<x7I^S^OGjvS0?a*jlQT#YM`V<80|3"
    b"k_67z(>z<&n)q2%8oaQXd!i5E3j_dL(z&;wbVyDjzbzW9l`z~Jy+xzZ=we7thh+42Gr7D8qm$FmB`=30Ldo0F=;m{&--aYask8H)"
    b"40;<Nz?7N%QN@{uN{Yv6%Lm^nwH-L5h7O_H=gyqg!Hs%hC7DcK*s6krd*P?*VV#?!Jwk=34kSF=sjY>1ZtG5Cp}F?z^O_<+Z{sR6"
    b"bly7C#-W}0=vOrV)2-U<16=>S#io7{<@X{(pt({R5<26Cd{`dDNXs!>e!;>Z09t}|Q1c4ZkgJB7fz00um9L>>50?b!elPoIw=v@;"
    b"W6MRgk3N(>)M-}=J$NStH9OeukV!}c$__2hwYE{*RH|sI3gwt|rNxr6g4#m)A#s(elQ`pJEVOPpixh}Sz#?15iIHl<mXL>MThwp{"
    b"8GJ#E44E3q6NtMXEq^l#RCo0avL#PU+ZiVEc*W^_tK>F;91V#mmXf(_)uy~Afffa9u>ns#-|s0y>S|?|#Evq&`b7C%iL_kV8r~z`"
    b"xcfxovSj)>j?T{MeCJ8`{n3W3pJ?aT)06X7MMLr+Hmkfv0;Xn<VNkJcse*&eJRm!$qfs<E10EX<egBDS6PwCzMz5xm%fEknxVwL("
    b"2P|sCOTC|L8ZpmOjN9_JQ6F)+OvO_0)M0`lOEBmuB4vq6G)v;5kcRO$o>V||J+N6FNC>7YRw~{c!irUR`V!8`zsDrp`EJn+eHmz0"
    b"6h?aVPj}FWtTd1q^bu_K0eEy0dCtaJ7=4|$fwb4e88(e~HoivZ^L<$Spn?!0P|H@|$0Y+JlrS56eBXdH=pn|1nTx+QrW<OTC?%D("
    b"QC5o#2mnjF=187poc1{RaBbHv_D;JhUJAJ`Se^@MNyYZB?J-+0Y#8u!mw)=_ez*+Wh=CA<|NTft+KmX(fiU_ai)=$b=t@oV-Ii0Y"
    b"|Ni)PHd=B$o9^2#8inC?Gb-Tc<mTf4*%SvsGQIqre%^RtlkgP2Z0|j0yy&E4$xZS+epD5AR1l)m=eK=uETqIQAb>;`2Cf5KX$z7f"
    b"eif_OaMyxzUQ{5F=dko{w8SQdC%=WnaNAk^R;$DT9>tz^7_#jYnbHdxxQG9IvXsi21U`4BTRjVwpc_IGaj`bpO<*fQ7`*4ipXjo#"
    b"Iu<f08VsAK?dH(ay^S;dp>lYH@}0hy#ZG&Hqa?S@T+3pQo;%S-&5ikV4ueIK+COkQwr6<M-O!fnz~0UX0oJ1c(bF%{C^{!3kJTTV"
    b"?xVRncTXd*i%pxO-R5PudwHY@#a9CQj?#TIt%V=ysC5Hv!J>nK7rq%1$O@vs^JtFY{}bjYi7#Yn0_tOyZh-c1X|^en=5;6cosS1s"
    b"V;tvD<FbI<uZTv)e|)=j<|Z(~mAq%r-w(f<4TBQz+<<@_pyPr2eisCd7|ek$UU#X+`*@p^i(W#068JjRV(T5cfq3P|s(c1lzz2*Z"
    b"F#rNt(t}0cKPqL<v3B<_XmzP~e8TqSsi$VwKD^X?cI|(h%pTcazTY7tIv1X1!Q%7rg}5of_Vju@*mCZw60DSKxDvR@9^l|O7ZMJI"
    b"RR^64U1s%k)dCqzs=GP=3V*TyXXdRG7`5p_5;TIUOo7Y2{fS3GW-l=f-`Ss3w$<4?0u(oLwaU1Q<_POJt2k60;J{iqD3jeBdvOr+"
    b"jaHXA4%L7S+a<{MIqwMH0L3g05(^Cj*B<Hv#+9&hH|=mUJ;E9y!0Y`2=B-5v=Etx;M84CTd<;bA;|2=|<b}SEVoy=*Pu9gx$&_7I"
    b"yhs7rugJ!Gd?>sgVGpgk<(&*VhON4hzt_OS?1tQYC%1Rg-~V+vozy1m&H+qqxji0yr4z+@0RwM|<p>FMNA})(SC6j#AUEF6MQK;*"
    b"{cY~U5oBN49AAMuTUL;#t$r$?*JU4YMhaO_a)UHE5KF>fB+NNuWIQI6u^eVa#;8-<GAO<Uh5rFiO9KQH000080000X0A&VbH^~G5"
    b"074D`0672v0CZ(@baO9uX=G(@UukZ1WoL3>bY)~;a&&AjVQh4Bd2VBJVQpV*X>Mg=b!J~;WoTh`X>W2ab9SXy{cqwn82+8V!m#NI"
    b"8nlG=PFve(<0!4FaTEcaR-LNIAr7@_oYZlOIQ5U;Yv=m|4rx)VIQHYm@3&vh&d_3Z^KWlLSA++ockd7`sY{8tM0c}E@BFmi^F)tf"
    b"Nkrr93@yitW$$4+dFmpYyx@203C!3Itvnt`fhi{r8tqoh<G}R~!b}D`z7lwYHl9P+spfd00fN8j!xG(dN!Uq%-U)X+fdaY-;VkNL"
    b"#HcN>*mV)+jzV)!B8R+#oPb*Mp69xnZ4vsuCuD%+3#>?Q^$J@#L3Zf6MCjdW#W)=dQ1F5sZ`<48;8id9m=P%n!b0F(py}oWJ7-%#"
    b"VRq#)Mgx!~=&F_3WP(6N9sq3@ZHUBy#5QGA?ljr$>~4sJ7fQ<4z(};jZy{#NoQ@`c3`nZ6C+M1T%#@9Yz}CjC(H^;A6j#IEfymK|"
    b"r;P>}Gh`%h-e1}c1dos5gGi;g;|LN27G5!7*=B3{FdetLdq9G$6=pPf82xQjP~gtht3^1r8L=q$Lup|}IR7@B90RtG1B2-fqbZn<"
    b"JH)Y~IIvv2p=<|YM*)W*;HoMze`Cp=Ps~<ktqO>To2@4tu$Fnz|Km$Ho3Nva65jK{Wy%+p3Tv}<^EjMXvxoVz!VF4**YIICB%s4?"
    b"5DsLS6do(!`W2k-ZHcf#-wHY9R8k0>AH*?Rx5LSzdiIt&64C-RHwNAG%T`}?NWcv)VjQ4gT#K@Il7L$kYomjr*wn!Q>yR4X(^GrK"
    b"W&b$~*6v=UT}0Xyq>iP2H+mcO%Y-KY!i{t^NJr;;&QIiwT)7Wq=Rj5Ywt{fj8@;Q`DnLLu^{NUVYYhd5F~w2%u5zW;@20~lNH~!^"
    b"`W-JvDOjiZTcUOhfe<XI{Z>mdP)lUB0#RicG&)xrlG`2g>umepzsxeRXFQj|#W1jJl?Yd{UXrX;iHJVIo0#dCM3ejJ`0L{>GL!g4"
    b"rilg@=+mbx^wpFxP*d6QYEGp-%xcQor;xa6N0PgWtFCNnOkCa$GS`*S(&qZ=nFm#ju^3sy`F!}4SR+yX_p0uL&xcjtuin?E*>JJg"
    b"X9Bx~IrfBten)L@w{sph3?<KAe|6Bu#{nvor#c_hQ$0@S<GcICay%d3{6sWVF6ISUAW7n&*3}z2E$9?dHtM2wvz>(X$4BZ^r9)DF"
    b"Q8SD8l4fZpr5GIrus6H()KV@SN({x@ubIF8%FsfC(M+$loTN#qYMMrQbNxluOm4DH$uR2q)diohw$W`p@*wIAp(7nmmW!w9Xg>U="
    b"8daCB!$|&CT#nQOokco^uB%PW{uRB>jBrIw`kT>-3l)7fPx{&BtQ?uSS*VC9O3~{94pjT9>Zw{os<8wi5wwobd8$S?<Y53ZQ=aQ+"
    b"w*vcMbZAj?6lqm8&rh6)YCIa{_NOhTYKWm9K7EfxU|VQ+(O+%f1LQinIy*Iirf((Xt>O)&{ip9SHEO0#>>S|?-CXwq>X4FOR5s*2"
    b"qRwxp6${QuuJDd7-ugN%9vJy1Z6=<t&FI1|yP#HoW1s#;MSuGkJ(WNIkD7*7GrFDYLOqMQYcuVNt_lzcz-u!y%FoKxpIK*xE_2+^"
    b")eKQ@_>X>rH2wonO9KQH000080000X04ejB{5=W)0HhZH04e|g0CZ(@baO9uX=G(@UukZ1WoL3>bY)~;a&&Aja&>NBb98TGYcVo1"
    b"E^v9BSZ#BoI1>KuU!mi!YVeLt0KY-D_>jqXc2k>~%*C0xyNa_aAqkra1{OpTUn>9oS`uKKIJw*N2Mj{p>TW&V{RqP_E~^xYHAivE"
    b"c+TOHiXlxhdW-I2#xo>%DG*taIE8;Xkv|YB(8XeLitZfCb<yS3xn&qeuNQCftbobIDknwBo98tt*GU{Uk6GD^ifn^&BIGcthrhyO"
    b"Go@%{L6SeT4^@~K8Rcc!j0nETqd4Kc-mmk^ISP~(6Jt4sao;L<nI(7J>|0<Fc-E6<<I{`JpU<vfw!uByj%<IzIG_5HF&TN$bmE3~"
    b"$ZQWroCznPW81{&Ev_z3f5RWnFFq_l@Ue&BXNbFeX4@_Xe^LRlv+j&zWZ3T1p?ntkZa5`u<Z|v#XLdA=Lh6pEo)blU>e$ZM7-%ge"
    b"B`M9)J6;H0Xce;&pH7^~)MMd@yE6)A(wWCW<&;G}=OK#-nT}?S3bj=$o@!}-Y)_{SAGt0Morx2LY)V~flZkJKgi<=?#I;?=X{3`l"
    b"<zW?Jk>#}q)Quv~aVO4bHXgIco=jXCy57j))c0rOFbsXhXZ)E0Ej;l(n=?j9NU7^bHXqZm2e!}%lrVc_6B?1R=eNT725+iF;4;w)"
    b"96F+tXvCOn`!hOqBkI^5<<qejj$LQQ!_XV~&d7VAz<ZcrU+dr`^86{AFwbYv)CPk+!t61zeLG@s_1SD<Q>P7JLIjpb=LL>anpBLJ"
    b"S`mb83^;JcKCwgBA+ARpGMy2hk8BsB8+sm}g(L(;Pra|do-F1PAEq-v6MKLFJ8<#+0dnQtNL_rt-|O`lj}UBm9L1dBLL_FDm!jZg"
    b"(?3=w!4N2F2GJ2RV8l?bqO3qE+3*46V$P}H46+w>5NgGc7^PWjl0QZSk#<R~M@m>G2Vpqeg4<@lofsxrh+_tG>$J7XHF3<ykT1|<"
    b"!c$Y~>OU=Q!{UHj2HAz)s|EVjnm@331##?XjH6cRUxL=+ooUKh5|<o(CrQQUMUfS--lH_~>3HX2r{eq)3#9F7-aZY`Dii3jUg^ou"
    b">la*9MJi)iN1QN{3w&RYJm*CdAi*Dm434TH5a^U=Sy@uKD_CU~27upM<(*LnO$wOG`8Zt#MkS)5SFcFdB!vL9HA125=m>p1`|@S}"
    b"v30_6kvVq#(2iz(3A2|oz)iC*PyHIDN|&`Rw<*Q<F@s9ix$h5<rJkTV$58S*_priVwEr(1gJo*$YiVw*q}mV(1S~;dj@)<5mYUjO"
    b"!WhK5J5oTKG56hi$g>h>X89l|ZtI7we1IY@?SMqcLIB&~g*X4Z=<7Z_U@8h+t~aE-Rkm)Q59nL%qoaL%BP61Uq4O@((GYkelSNC`"
    b"u0OT;3@u=t6$3zQo)F46(5z%q*Km57(2!LUg%-`KRG3=2FB8o9ubFkS3FB3jRb>st7<$*LAR^Av+KglLsBfA)>ST#pwYJhcVD(<&"
    b"$;ox*rCG5dN&Ih)Wz~avn-w_a0y9n%qE|1?GOG&8Yd8OjzBe<`#Ii>&X#D}%UZN_^3B84ya32>Obu=JSmhmc;c9a%6&+d6qtCGw`"
    b"+-C@ulqCg#QOXsO$WY01DK5+DA60xu5*d4F$RbWvl(f#$QkuGp1*kB7H<b;`>(Q~jyg}yT9ABTG-r&X6Wq*0SWbfs0UsjiQ%g5{A"
    b"m+8&><x~IXzZq@i86dTXQX98`;y{7jtpTAmmd?-1R2zYoF3ekwel`Y3$7+D0gsjQ{WIum9zdAcV`!d&C00_~F0Tk{I6fXc_%$o|U"
    b"m|e0}aVmwRfRdWX<}Slg3If!S6b0FKqfi>J?KlKkvMyCd<20{CDccWtlx3pcVsN(<v8a@y{hIlb6`6(#br{7!xS%=6AQ%N-bw~Q0"
    b"l5&up)k?12WBUf3pW?;I=db7UMXT%Oi~jRe)vede5;g!h-S=gl?m6-@TlHQYY`|~y5{=xySELXUhLrLgz)w<1nUk186I67VRRu}V"
    b"9VucGCfwR(O-D%~p$(u%AOw&Po2-FdCnZ=<*A}{h6d}ny*_N`o(pwl8u-8x?02Wra@@RMJ+5>U;(}m}N-7<>0=No(6K@OoHH~@&f"
    b"<=P1UnL5*IFeN72eYr1S1NFw#o;LNa-E*iF2e+)wf@|nFrdHax@EjzFClDWiL%&&f&maA3;P#B)wMrrEuTa;UItdF-vjPZam6|l$"
    b"Y)A?YB-v_!M7-fy)g<D5EY@<|%HRwLIbytYP&qD(L0~}N>nq$SZrXvlde-qX)zQuRk;U!Gk|!$J=K@humFo^=tfRO)?^%2Hmx6)i"
    b"ffiPeyeNXs?8Vi`i*Hx0k3r+Br4>sG(u4=}HXK_82D7->W8eol`tD$<jc%a^0^08qG8A&71de<cLjkf@T$sl9`Q_R9$<@WBEH|x?"
    b"(Qhku3W#aP-zwUzCRB$7#Q>>IF1B@eYhSF*EnH1~{4Im4qEg3(xD+_M4L%V7p`M=?km#Vdb{7nkT)zW4z`UWmf@Y_ZYC|;=Ftc;2"
    b"mi-7eQ!UirL902aTUT73+)1(h2<3=^lUoz|L=-;+4ecJPMI6^1YLG>cbi5l2nN{^kU%%S{rzZBYm+FLmgUde`>Zbj(W5R3MUZbS$"
    b"Zm{Z`Ew2@6b}T^GKed|;(H#ycHPk<U;QA)4;)JQ&AM)y|+kd3lFajEybO>~pg${=au*Qn4loAIH5kuFOXI*5xZ=b-;_jj)<5LrG1"
    b"x>_Yl#o-_-TYmYrm}5ygK79KWIC^L?|9WzHay7@N=YXC?;JmubXTYYUGEgm>4a>qGhJ@Pi%z$#C-aw6fMZxK(^OIi|YSoXxyng-H"
    b"hs(2%K)vwilYa)ThlU@&%r6u=6_5c`hfR^o)VmF9|Fqk_S7*z!V*OD`TCJl3a!2jg2+8&nb!dE3iIgUZkmnSjFu3^^6Y@2=i?c#2"
    b"*qbejeLIg;BvGI1ESl#=|E5zzORz$*%7Yz176++KA<TjSh@v~T_j<3^vEOKQorsJbH&+@^L?FExG9R@Na9kkP96j!qde<)X?#Xyr"
    b"C!Q65t)|l{h$KM)k^=20<O!{Wq7S>22Lv5`e+9C=ZfDKcq*Sd{f4AB96U+piJL@AuO~;Sw@7Nx(Cl$44w!aLz;sQHEVKXB@zS1(R"
    b"(in=eR{5kep2cL9X227uaZ|Ty-`<Z<8;klz){<uB0NDq(ODz#}j7Pg(7&LpPcI(jI)O%tp@~0P7^u>iX3PTu6HiEI@X&7%voMK!P"
    b"H1#Q1R^;Zhuys<bDtSWts@}k9r=&%kOHveI%rc5`zawc8#xSWxOrz<*V5HdQJdkZ*fYv<81LJhf=`HkmltpMmia$zkawI{Z8<z2g"
    b")_R){DgDCl5o>ytf(>L*4p>)V*AN2n<`@JzRU^==s6V+*^NCG2^2HYD+GhR$3_&79zPENPL_IcCq~H4wP)h>@6aWAK2mk;8ApmDw"
    b"{D{~A004*s001EX004Alb98erc4=f~Z(nkBY%gqZZC`D5Y;<33Z)9a`E^~H$l3{DxFc5~n`&Yd6_95BqCMH`+(|L@oBLtEzkOl^$"
    b"6xqHcqOv3;858J_pB%d+%eonaxjWr^uO4nNz-oE>GoJIDq@{RPkaT>*$xJX^&g0SLFjgiO%#jHO1Kg8!v65mBTV<9UDoX{jJ=~7q"
    b"Y6WdnQRR*+i65)gH<XodTnjIV+Ayuj*vm#}CLIZ^r|~cuUX3uo)p+#bdKkg6Oc2HsNM?+xy?Q5UVaPEqu~>ce8l_MAi$a%=%?!Nh"
    b"1<=f}lDySJy5@!3v2+|Aqb&V+66y3hI&ackli-rl<gbz;ZOD2)ta)A<uJ2Z}>D~9+u$6RsO=&n^E*=-_`F)q%ap}@94EjATb>)x?"
    b"l|MyjgI`CNaWWY`pkR(MKli+x9n0BEGs}gEyxtSZ2=)-zs`SmOa!uXP_C!Iq3f{kG)xQZ)b3>;F-k%Tas3UD%;axlarg6s|X95{*"
    b"xeNflLGKhDE>a|Tetrd7Q#x|<cYJ&E9ev_6UNzOn+l`+udPx*k(pFk4<NR`X-tenHB5YnovIxLL&Gr^wdRqDA+)@j@|A*g(USrXA"
    b"|BD02L#8VKH!D}t871stT*nii(idF+B8qr&^2mqIsz2=-2fqPOO9KQH000080000X01%Hqp|D5+0LTmk0384T0CaC}Y;!MeWp8hD"
    b"b7Nm}X>((CUt(o$V`wgLd3W5s>vkH+vM~5xPf_3L<pw0~APHmRbr4_)TNezH-L|%NtpW-t8z`Cr33>0{YaU`AV$N&Kd6RjPiA!cx"
    b")(ueiKC`|x>b3+`d5MgSjEszo%P(5yFry9Zp*0^@we@P0so;}?U$kq}zUlQEngeg9W@cnfP3_TIuGYp>Tba&E>znhzL`$AotI>MC"
    b"(F)m$meZ)p$Xd>xj3tyWWH*~s7F)Bur=zLiOrX`Q)>)d5mieR^^Px5~=W9p9_ZK(4TkYzm*}CkdwYk00mL~M+R=3xy#d?K}cH6y1"
    b"=CigimMaTNjMoTOqjN{?wJzUl&U&%1m#a50z}aGIu1xKH=e(Y)HygQ&=2crWXX~l4vh2BbeRHcVmiD7HG>2Jb^fP;IkF3GOGMC!I"
    b"UN5yT)_iC`Ia)Hicz#N0|Ih#Ne`-^sZ!e9NZ2@qdyUUI>w>5LK`0xK(S}>@UF*UKp*5<$eYp|xyCic?Nrq+0FYE`ZCyqdtXl6Ius"
    b"{;=jN=x9B+eqWndH?29w+|jJL1I+-a=6Z>3HOzsf%@a7>PQ3@^P3^z`%N+|1_P_rx80~QFp^b)9$QFv)+=3cB3&t2=`;Y(l4>?@="
    b"^+=@{xj8wYLl}`M2XsgfE!P9;PmX{2oIN-=U)t+AAQ4Jv_6SgiGs7)9&rbGt_@x;utz3NF&yP-v`NC;s^txicKIxwt{gcvYbo%;r"
    b"sca5U^2L+m(n<ATv7Rmf06h=X_03$`nWg0np7Beod!u(hmx`?#fMTjouINejpl6R(H2A4C|6wkxnmy0JTrRY3{YuMk3VHa+X5mA<"
    b"^!|Moh;*eHTHiL7Lm+#?r@bWn99T0XB#j5H8IGneANh-XH34)^t-g3Cz8#E~_6#OuIyDJbFqK?-Xu=GOvh?}jp!-<|u=KNfucg%_"
    b"bn<Dh{f(d2%lxo+bJuOO^v2EARr?m+B=*H<;s7zEU)6gbslk!>IXJticbj^rd-J}1iG3xI81%FD?fbjy-}Fx7OfTq_#KHS7p)&BO"
    b"pcjgI{jQlHfLp!Rt^T>yxV`B@A$4F!&|@WkaBwg*N7{F5pbwUV!bx&ytc+CkK!YE^cGnyszJQ1tjrQ$r8feK{X$a&Sjrh=DVh(;d"
    b">zTH8Oh?<;Ky&;)i*tpotc?EDtldA*myx~H9+4oI#(Zohi^nITFZ>zQ9^KDaQ1=Q}lww>oIe7Q3kor4}p`5R1)<_%tTF}g?10cZ*"
    b"w=ngdH5LnVK1>c$^c)6SV{Cgc8B-tv=njXkK(xe;me67)^>=FO9>4ybil=@p9v}0tmgZ``oMUl;Pgs--z?*J6&Ois`hR|vZGxmJ?"
    b"tbJ$$UtjkfbEVnvd-({chK1bflpC$Wajw;A^a>}yd(B7SMh3Cescj5RSPazI?d4}!_0NcPWVP;e43^M!hQ30JPu6Mzgx<GS2}i3>"
    b"fwLJ}@8&)7YX_U6mL?{W`T&@(IkGmI<v<NsI8b(F0;Drz1<eg{rPvDt*G&Hzb|2mskl{P<a%7p)p_7&4q`xpXSj2LOcg_bUAtOz-"
    b"QyL&2-vU#5ThpfIoH2!8Du;!9u}r_b8Ce<@OmP<&&*OVzJzXUeghA^k&K^vQHB6*ruh`Okweq0-ubS4!a(~Oq{}Q`f9M27yR5J&N"
    b"caXQP=VA{tWfueBud5nt6j|ggIt_@xzpqpa#fNlaYOPjN(*uYGibJEC_~B&d(3a-F1}4Zg{6pkdj$B(SW9-!a@dtedeh(y7D-;hR"
    b"78A9lEGU4C%O9O+@4PwiuefOFfbY%+2J#0a#EFTNDWDS|rEzX*E|1Qx=L=)-Lr07y6K^lti8N6I1K`yJN?ERI5-b%|nrj8j3>8H>"
    b"g5GeDh=+Y(M~M5lMLJk{xL!;x917M~h9HnES;){DtddZohC>rrCIEPx_$%cbzjF`29%@OikoQ`xe}u0NeA9t+>#YcYQNVJaDLmXK"
    b"5KJQNO6V0f#qWx{$ZG|UVM`wKV#bzcmV<&OEaf@K3yp3=AOoci+zD#_z2d%_DLx<{cKNA=>@U0~GR3O0BoH{+;w~6nrUsx97ZMO5"
    b"qg|OBnh!rYBP9^e*`FHZuxIAVKzI`YTIBh4C)9mOTS1LRNad>DY(A(UAvjbv3uNRVLr(S+z=-x*W)diB1-SPN=EmbgL}|<CKtsGG"
    b"ahFS2eAYsAm>mMG49#T1a0Zs8v|(-r=3=GY%`JT2q*ATr5@-T=KD^uq(mBX=^<JahRuHL?=miZh*956AO(JiNCa;)E(_h$o`Yxv="
    b"(GW-^AvVGUQYKXrPjOqMhqPry&UFmI8_Th|%5ht8&LAl!%-e%=j@>*Qs4NKJC=`$Kn<5H_d14_!B7jYR_8wdWv>qnrCYi{Ge+uxQ"
    b"j})R|XQ0K7Aa?yQ=*Dokgx$C%VPL3daKK<P74NI!uR8=Wy!ptk5toBq16Es&dZxn~hzf9o$S@QG8;&2=++4n)6B`O9aL!AleKevG"
    b"s%kD1OT#$_WWJgwmS_11zs>@FhSnGkQ^{1YA(*Q1(wNQ6C6i4dl^(*8bzs&!g3`qk`jVF0qxc(a5D$3crL}slCE(=NOQeaX)e^7r"
    b"<xS$1<W0d^P)IkXV;d??X0-&c$4ucQ*FL+-^qQBrTl?f?Ph3_-;}DV<c%(#KYzbm+#IRf>(k!N;tH+|2D{aH=V6oPzln$6(8pP$_"
    b"8z4)k<(XCQ+qU;KP~BLsCU6*q1Lo>k2XV;)DNq*ueGLMO@||H_APaL)tm4NhRf;A^(nyCwm}Y*ZJ0z{@bE^+>xIO@J*8-{$(xea="
    b"O2sq?svDg(6SblzLVCh?OF2Gk+-Qay#Y3fO%+gxla99q%vfvRE8$6QQ#mNo^Lhx=p52iMp_CISbIiSdFXp`rK4ft^23(8&X&#**S"
    b"))d5ZpoXD|QUr7j0<{p%#n8tnV^STENJt+8LU<0A*i@)l@FlLafw^1}Mv*HUz$u=z?%Df4A#&$Y0A=CntzXV?zr5R125-p85OcMJ"
    b"p#sP`Zrv}nGO8VqDI79~8myO&y=1N>9>KtC2(z(V8qZ0t{xqRuCl!7x+VVjAVLsPb+~5+q9I)Vb@3dt3Fv(ATEu>PZUkk_H8IK+x"
    b")e7ovEgnL1SvWN5Brzvb??V0IPakOJho=1k<8+l<G;c6rOOsi%Ji$2tJWsxyMYUH%35+>)RD9<V@vdDrjC(;ZQ)>q2J#Tw|0xnp~"
    b"`%c&k+p$P-<em-60eJ+V0wid^YRSUex3YMkjBNa$wd8)dhvVH_eC)OtYA!q}FsLkWCzQdluk6Ye!e!ADDt&B(-y%BGw4E`7;C&r7"
    b"FOVnAp)QG$`^yO8ONZd`305=M_dry1D~rDwZe(j^XJ9YPTH@ks=jQgJ)ob^3SkkCE>Rh&NTRJRc*oWe{aZ2z*+=B%30Lq+?tg+7g"
    b"Bk3~5G-?~275src)1(bVepXL^z%M={zkWvU1Y6z|c{orfiWF01G2HGOZD_;cfTgSvP*}Hqm4m4>f!8h;s6SR14|V*O1R}5Vw<Yg8"
    b"0r0j!53uZ!SL{$J@eWsmJD{zyQG<}MUb4~^_GHOV#qrM1fWitXsr-piO5y7*iYY}GWq>I6GF=n{T64#FPbjHwLyQMFJ@jA+&#$8G"
    b"GLOsdqyE$${HSr)_f+f9>#EA_92HW^!w28^U4&6X)qS;OlD94gC>7^-GB)3=@>p?h<tY%A*SMo@v{%E#D|+u^06adiX5cjIE*4xr"
    b"%e8;CxFf9rxFAEo3ZJcKIz4x4g%fYVT-u~1Fi-+^OuR>UB)Bp}W0LYn;|9C4J*Cq%{DNH!iwW`JJq?HTR=ADNOv70(Nm&oPJMFDC"
    b"d`9OdkSR2lZ?!qpl}bCPjkhJRJmoPNPVplw?f5iwD4@^GnZ10LixwAP_x4gl(QcRc;GxPdLzGa4@Q{b!%K6tPtVd8$__ino3vWrk"
    b"EAA;>z@$5XKA7^z1ub??ui>}K!tsN#s~fisZDre<Gl9+fe@Cu?6un-M^gBpDrmBMCll~?6_eY<KdInT7e8C7r2l+Iw<G8VSxW+-b"
    b"P~}w>8g(5Q10Tdy*0iNzQCPIj-((lW;KGCQSZY<_W5lc^kjsHOHaMBAYWEqhaHjB}us|+j&c~~XQ@hWHUiIN<RRe4Zs1Oz@{)z$l"
    b"iB#zbcx^SnA!{`rq@PJH;Am&E4D%|`z5Edn-c!+sn*Zw&(HRa@K2R7Rx62e*@VDtz;6gzW(cjBEM8$pKAuJ^_j;M)D(qAd#+i%kT"
    b"mnokDnDiQoY!N3YNa9eY+aro#D-Wr^3p%|I6nYRVh6F0s`QtcTRTYUd`?HyA;45poj^&d8oFd1{{xR_Fdc2z?{IbFx;vWO6;FG0-"
    b"@b<{EF`pcUQu`3BT~iuTgp3;fj+b|7tDtip_q9d+BMNL&QuuW+s932bkadvaMt2o2`of+*&+VCIOlt|`tcmmz4&%c$h~22=O2oG-"
    b"g!4|ld)uyGf>eI}zI}ezt>3n9uJvx~9RHBG-nrAST30vSuUi^>p-v?gxH!b>c+SyLWyl(inK8FUfErH}VHGW#3iPdc5zCfSX*eU>"
    b"Ky*TfgpvVW9+iq2ILp#WO~?eSm}G(EO0=#SP-Q7@$Wc?_oeqT7<P8cJ&&Xe~4OjU?LXjY_DM&LW-r@sTD^{v#0u4yj%o^uIyxm6_"
    b"G7{9G*1l-{CXGdQ2_+ICX$^^Z`w0Q1A34I=nrvopRCfP6U^{Tbq1Cj1Bv|{IsPet~mz!==N7zcmL|RMG<T?htC98+4Mg$>HA){|W"
    b"A#1uQ6-}&&celD2ZKA4N$4AtMGUiHu1d!|{msKwFp)FX5v?Sej&@$l<ck_W`d)nI#<=C=tYMVL9z;(&<!oy}3cAX?tPNh&Xr3(jq"
    b"%^M{NcB0@t6e9gLz1k_wt24lw5@2y4s8qEC>RH4dY(AP(z`qZe1PQovoO7KDsB#~c7wZ3HqWAS0j@7sA2I9KgI=gFM-s*SPpIhDb"
    b"`*y3D*hwQ^PpV@5jpnXlpR!XTNa{R2xcu<<*VYty^^6oUh_ayB$S$}Xd%XmhxCxhlL5iOPNGn^h7V_UVN30eG3B=p!U}9LXw}|B<"
    b"MS6F7l`;>z;B$+r7!+4(dqTv_k_U=F0o#ax$ye$j%lBG4r&X=B6D;Po-Z{rpjlP4!4gT!v4tW@z<K#hwZl~cuF-4h99w^isJ3Jpc"
    b"K=;^B@P01qET-0qN+czt+V`R^9zID!bXga?qZ0>3zPeJiuO=KVYZ~oXE~7!naQP90)!>~cy@gU(Q_Lnl%93cs_n^Qb3DL&<IqBZz"
    b"CGv%0seF8LT6t~s2e38P&l=6v`vi44kp0~kst-GFP}^b><j^HZbfapF(9W-Q^M3nfDqXn+uku_7f>)@Ykt4q3>NE(VIcG!A;KV4$"
    b"U4|*8z15B-mC8rJVE7{(Q?w&~@2qF;`(HIU7Vg8aX)}f`CKq=F@0!7+rMQvSepquvl?y>SXbvFW6sje7m*`t#T<+pw$)_sfrfOOt"
    b"q?8sj5_`K^7>yDUYU<sX_fvvL^S4XoIB!lB;PN5hSl$BI%0$+T7-`MHYb%w@mF2XFCr4#qFv?cG5A+gh6zXJ0xhHG5nh+_PLx(PE"
    b";Xq-p9kR6~Ru~u|10dDwVkXMf%ENuN3Ws2YykXt%OE+SMP<Ws<9lWL%{6X*q1rI>cXw|nD6B9-oFllTAgH|(&L98?sp(6!MV))=8"
    b"`cw}d(R(--6t}FriF1XWVkh&`-bEcM2G<YXa-z5i0#Ma2R|yeLmEHbut7OHIc6+@D!71&RMYi5mgnkr(Ano6X(?Rt7kqW`;odyNY"
    b")4=6`)7FBLZ3w16Z#1y|ZrZiTW}De<SKOKwyvTMRENclo6n?s^U$T&y*7msMW=`m0f^WMAP|r~bsEb#}Gu}yj7ua-Bql&0V{!-ZJ"
    b"n-k;FvX^gymyXVQKs<r2YxummeAL&aVp3k|3FzjqMYy)fUP&~HG>6G~nvQj~Qc=``;x#Q<z*{|hk<v0kf#f!q@x8{SPgja`4~WmO"
    b"1{^p@_k=2Y1ruj$$FrNQU$NP&xiQfATX0s^3cn$hhJ)KV&<D8&puzbeaG67G0%uLKKX)As+&e3fzi)u)UZ1ymuoRQ-%qN9mOj@H4"
    b"Mfi}w*;pnNI!n6m_(KH>eP0=4eQluXI8d-4TPxy+1k(vJ=%qak7B0xH3*7Z!IS3ai$|7YfVigCvGYpq1%Tgz@6na<K;etb1(8PiZ"
    b"%hpjRwlc#dO<8gzOHK!&o{Mq_MH+a*82~G?=RlLIFc!<QaJfu{?eIt{vPgy7TTFvktK{X38RC;b^2S=oqNxK{hpv+zN!OE(IUOnD"
    b"0)EZH`PwG|D_e8QU-HM?ewy!DmaMmjdlm*JZR>dQG<owP{{%QUZD2vy$f_lx{L|7}(P2W^0=sWjc2U#rA3QvuDuJ%j2oZ`b7hx*w"
    b"+Aim%JfBqE3gCrYmS~VJKOcGZ{7wk!;CG1@cXPbD0_ahYF;+0kukw|RmV7l7$F+p^N=pWSSMMQ+8%dBdDkL5*aDswp2-ri@!9hr#"
    b"ya{;-8gAf?q#uD)w;lH=nF^8GJ=CnizazKIgE$XH&{}lie&TP1gm&ol5=D9YR(0_~G=(>gyJ*9`@xYB8EndXsG<B{p*^sy_Y>;*m"
    b"4zwB}6N@bdItxzpwLLezaTu`oIZost(%NBKqh(XWI<SG8Afky~+eiEos<%x2^6NWqx5UQ`vD8Wx(poXCmG?fT_R;xHi1O4@!gu|_"
    b"=KFZ?DEbifN-NSS+IwFPyf5#uzzlMR8wzYGi;S*!Uk$gfFaYo0#0vsMvTac*R~rf(G@WEK2QwNb8%0f3^D$<$V8PjES;Sj%p%#!D"
    b"=FiDK9RZ2>`<hSxb#K8!+Z?gYM#Nb(ZVGTqvS1#50yMACgv=Ov^Fa7ds7IUt#0j#wb}2lSid!*(L%GL?6sS>St@^NpnU+!*g(t>3"
    b"h;~A@<B2}hDybBUc%I#sSb1AI5UkGMh2&K9z*pxN?Ht`sGh=g3K1+C)HY5_5!QUwxOqv@s*}w~Oa*Onw5VPU_CBxho0F~{yTLoKe"
    b")Rg_1cxfE<x|50eDN(nk3Nd@^kz%w8kqC2l;w&m9Ng`3Z7rjQVoGn{2GWZ>h|Dx437G|LFwPTLfQ#eVW=Ng|(90#6=g)45C`ldEA"
    b"eh6FFxzZByrv=WjE7(KJbB8aOvRZvQC07Iz6sT#FPXlDJgcfUYf|k$GN7$3|pR{H#Oum<`C2&<HLVQLnL3+05;aXbjCqjrzv+?|n"
    b"OIG!VeNhOI7|6U%#KDgWrS@xnWT8VK8qD8ax6xwps&##fw<@VEDiERzU}LY;&4ji_G?m5sL=!iacmR?T`+MPB;d`ERYlbB{Z{LsJ"
    b">&03o;t-NUur61m-%4i$M@(;ghxVdQSSk@#Dn1!ihgvX!+!Ol_ESa_XMHb~|!&fS;CB<L&B$5j3Qa(A?-^CV{AStXD#)^Efg_Cv1"
    b"Kyx@p)4QMXqu;0n&o=x#t`jko1>PF0k}3G33pc>R39w>335h@ZC`~aQ0bkEZ9VxVOWu0k`0kioWGMrXWvB)AZi5<+(Hu2_0xzy;>"
    b"#W7!OM7}HTcKv!UBL=VvZK-AZs1BSDjD>?*4B%<#nDd6#lL*0pPB^LHB~0=->|PthoD1oF^;Edb{%vzQg7*Hl$rt3mo%>HqUZV59"
    b"o&jEJ8FK`yBqJHH@d3FMU9^77!I+HYvjQ}`k@AT*(rdJE;#^#`@#lhm65@pB5hZG!(P9F2ca-Oa53kTTrnSYy9*sy(H^zf9cX(d_"
    b"c}ILKdLK*P$FleF*!y_uU0Ezp*T}}!i^+UF^V)vxl`rIdcN_#O`D*gzI)O~z%Vaby{g2V#48Mz3*sb}v_=5SE<3`%L)my){8Vb3<"
    b"yd*`pHRv;yP<QO^=N859KvW^e&2K7iG{>Hy3x>0Tg+8(1&(a!TEE1_6cC;Y~rYnuK@vE%TT+6dDUz%uop|S2nH3)#dY}hL5XYDsY"
    b"vBslGKo9`N@X>N8x`iq)(JcN7pq=boP}nl;{+Wdh;xBgL@0qN2r3DrsONnwph93Tv<<2(FM5*Yyvg7LF>BnVOB>!BZIJ~PXdf(pp"
    b"y>7hb4n=jfK!z*rdx*q26E1UdJ(1Mw9|0`~KwTkDmBR(z{so;40>Z6e`x9e2;=3ww&IEqOAxRWbTy?!Q$FM=6(5`bMsJBWh7tm7i"
    b"pt!IQ?gDTvm?6-re>7lq!oLwO)R|bXL`G=_YzyzHv<0^jT;yneSSp5hD!Hf&Rlb0mugzc?>X=WDXv;4)G=2&XA}C}O@_i3c#BQqS"
    b"-0GJ%^(G0IP9hAs;VLfjh^xIWQG4dXz$2G-c~#GSzN*9G{(WtMAj7(y^#YKvc;<ad98bbMGv<}f3n@|?B$NCGPL=$D?+VD)7o}x-"
    b"2B=1aiLWoZ`IQKvnkbOQ9Cn4?0m*0P_v2^YCfkAY|8i<9kXug8u`#Wp!99*iS(6#DCSfVa_#5gRNS0P01i&zrrTAzZ5gmkw=vyYf"
    b"`)awA<l)8}1k>_8(h(9fwft}-Zl}lynjWRx<-)L~LLvq>FS&>Z$o||x+M@uTPzcQQ4T@Z%oYw_@mD!n_Px@Y3dMvo7k{*lhtD|Ro"
    b"^R%X?X^|uQ7NWR{E7pMqqY#iv>(R)lI%xI17@N>OkcqSCf)uv$OQ?>jGzrxr-Nm8rae#>5E4U~130}8lc_W08p<dyv*F)Oo#lxJC"
    b"?-{+h$_84!!8^N{X$92aqT}N^Ef})JpmUY!1Y5c!Ian+)@?vr8<HIE!Q89qcqlNYk+zUK#Z(;-Od6ONBF<J?}$Eo<`8eWs39$fP9"
    b"=EHpyTvNt$np7H~g`yHnHT2}D`0#=q88L<jOc)moR5M6r5}ukw__iXgXz0>`i!DL9X^$M!3L0YdE(4JDmdW@Ftxy4RdL~5;TM`KA"
    b"UQz@Z8{o=AYr?-^LqKYpzNOPNlcI(+C_-RZK9-6m9>(c?tq($QQW8WZrZrDVTuY$U%@RYcz`Uf%!`ltk=0=QTL+lkEl6-gL9gfHb"
    b">m}N|orG4cox7raL`LUpRAHjEMz5P|cR%F-`wJ&$3@Dr+)&)6q3G$VDKOVX$MWvlXYNp_oDJmFiq-I3lGI4t!oKs|cXqX1a&J+Ke"
    b"#lRn<%>UL|nG0+_?|&S7J$h2A1n);d{9Ng9f_H4(34DrLde25J!YIdoeY7;kV(@<H5|=89>Uf~uweom6Tq}jmE0BMu#PZ${pVc<`"
    b"Y<5#P2F3*?F#dpY0AcH1pgZh8xCrtR4iYE5tBcJ&JX9`v;Y8*eNLVNJKR2Eb?A%o~ENn5<XhX<K%AM*j)HbPO;0cr@nN`YD$$jZ@"
    b"8^uNQE23cR{yss>DDm(Y2#}0|Lbo<(DC9$g^E_Wo%#}3|$lxtm>Xnt{<ez2b_FC0VNyQZ`a@JC%Jw;F=wR3annxnM{ALY|s<#5+A"
    b";5;CKrN9-+6@}wJnJTxMJG*2}hO8k4$zldaC=Z&!J&ZXOc{a%JsbshekxtTY2k;_pCaV5bx_S}aC_ADHxo3UHfp~;RK`r5*5DF)Y"
    b"OE(c*Za#-3mCyoiNuE7vT65`mw@;IzBl?VjB_1YGsC-^cC_0%5vbKrgG^WM?AD}n%Vrijaxx3*d=(xF3q|Y6*>`t)ih$Em+#q4Y^"
    b"-pdrz#{W;LU{CI$P6~w}Qf?IRrcyQVc!6SHy#9`$^6L-q(NmOSHNV<_?)vX@+^C^BFqTRg;1tZgj}lpIHlT}xH{siXvKyOAv==UN"
    b"a!j#p_p@nMyq`GyY0#;Is9%<-$zc<bIY|ivT_I2qD{1CmOHjP$MA%r#6|McNhlZ<OMW{>3liFtM>Ck$Vw^6_a(sZa(#WoC`)aR{M"
    b"n0F#~@V@m^e&eqptE{T7H5Jf)KdMN<Es}Jwkke0LG?-E`s&Fw-cw5<$S9WVr)FPGB+Hp9dP2WER&(bwy$Im?;E2GWjl;KJPCId@l"
    b"r1>FG9E#fxb(8V%;22Tn0!gC}q+z76W%}4prC?ae4Ebs!I^Jq|vNwlU{Fz;}Q;{P+No%J&M{LB6^i&z?t3N%^{DI$c+FqfrGunsz"
    b"^|7jJ!_YEb>qub-+YA*v<3}MeTw&y0dx2wDw>vbBU$8r>SUD4rFb4`!ZM?Fa!1=D^@kSio1SzplLI;~u4-_msHD>*x0jE%Fw5n<q"
    b"?MO><X?j8xQi{z8Oo)|Cx%l)}qo`FVVwD2LQ99QCDSD=dr9xUe3AFV+8Kj6AD$Sx=D-^If@x0(YFKhpdI?0NXuc>D$Sn=vtlxFi="
    b">z{fhPrUjk-qX{q)fwa5kyl;CQ6&9%Xa#(v5e<H{_4h}cGU`I!Lq=&U*vDQ$Wz;3_X<=*imyYkXk6|DUNBJ&|1g8K&Y>)-<(JDKO"
    b"u<_gcr-BHcz2o3On0!jx$R~h{f<#&b1r$?J7I+8;Gq$jLe=3xT*?P0tF84au+D|x5<0P6x%UA_X&OEt{&&bOKh9(snFZd4VK7#%N"
    b"zF|{B88Y4?uDh@T5N{<En#p^l8Z%Dsse+S}Fsvxrdq-p!OaS{dg`h&mktiF9{Wfl_C=`>$40eEatKnA2=EEz^CNHA6f-!0}6+{?T"
    b"-Oipp{)<jF!=*7_<+agzK3J7%Y=JsT`Cajtm;>rpa@bTTv{Z;#%*bcsmVggKLv>(7L@+cENenFe!1`%qKh!VrN)_*h;Y_ui-U_(M"
    b"K(obIi%l`ri@_0c^tir@VZgUQTB=6T$Z{xJa=Ad^#917~*qp`i#MhDZ9nT43*g-UFJl(6AcowM)mPW7_6DgeZI*I6ZRFoHkT*G6;"
    b"&{rCnK+Kwo1Ci&04l+cxJE6V2YwrQ5pbgq;ig6SYWm1KF2l-5xpx1p*5aNw6ioURzd&wI;Y7&fyvZ5s(pU4wCx7-R8DOMwuRU+d;"
    b"Llkr-#%y(e{6I&7eGsTJg_JAL$su~mSdRjf@?M1~a`4&+u4sR!zlN9hPI~g;bQe2r05(p_Ir0uBOQibcT?}q8@a@ty)pxgmI6S(f"
    b"avV)5u1%}2$-Sn9b;cP2h#U^7J9j>~)xQgXz1Icx^*=+ei|XrN`E}g7Ij+8dZ^xY6<a7mhcN_@)PEuDVsi?mC$$!t@Ti9psExu^)"
    b"T{=bgeKBfpb~oWjbog1q_LZIOU0$|#F6^yaJvuV@+0B-{mv+qQQ^am5E_Ii~9jyCHuLFf@n|uVEA~8hthO6+!vL|L1gWNJspp3+U"
    b"D-8za%wp<D<m?E`h#o>t1VWrBgoFn3S~*B4V4v;=+Y>{#!l_QIQ%t>J%L|iT41LNS8!0@tfPY)xP7fctS|lk%DGDXU{;K_}u-ERt"
    b"1s%JElD{~_Mz(d<ZPh=b=f*-y27CfiTZSAGn~#eB<M<(we=GI;Ddt+-!d#;pbXl9ynybW$Juwtj1(&dk5!$V%DDBo08PuMRycPi)"
    b"qf#1Xy@0<!#vPrK$Ctw6)8Z>HkyH2UvHx{3ANbDFe)06ce>U@kCQ;3=qnU43-uV}XSdP+fY)Yr$^AHb?a;@d_`N;h&zbQmiqyt(q"
    b"P(7ypNx(8wDgtOMB}KJX%oD3qFjqWg9#|-PZy0GlB^^KKmhwfRGCJ5s&VVvM)dq0rJFAefY_SkKzSFSosKkMtx9~GK5qAa22NpQT"
    b"JB`w4IEB;^%DCZWyXW}0>6l>zPQZ9e;uANa_W+;tgKau1a<<P`NjcsJB85-?i$0aB>a~jY)_1Rx1`*Ns`duyX{-lZuacJihKET`l"
    b"9}yUrxo;4T>NdAxU^jzFH1075AlAPhl^(XJutKD(66k3RebVASDJc@llcyXObROp3!NnaQ%R(uREc2ymJd)tRSx6Vt<@9lC7q7-U"
    b"w`gPu|7xu)+V;)`Me&5azK>H;v2<BqvR$@vDL&G<IY{&Y?Lx%^OB{9zCn*ImKtakq#>618xEqN(5r}RfW;6y}!B4%|aH)lqH37OR"
    b";UWy`D0WDGghf~OBY$Mvz+(1rKkpARg&;?Wzz&N!k7)D3%E1WXvLp@(k90r3N(Q(?jGnF}Zarl!gBb}97Hh;-DNAtvz73ocS?ZtL"
    b"N}bA5zium4h!mVbP>9<WRDz*{nyY1q5dRneJdL5~8P@wKfE>pGqRtZLCW&szYwc7l2vNz;uXohnEfDs)m+f4yTaO=iTq}~R-*htV"
    b"tE=c`7GxBUG1OlAi(8<Jrvf91N=n-UBi&DrN>LMaDwqjkH??iP;62?l`&iI!4t~>Nw45fQ??HS^Hq#d!5@$4y`Z4rSQpU-&*xyP&"
    b"J6629-*0Uqu>AX53o8qM>o|^Mh`RqPZt^NVyvN(xQ&>qqW<5wI(tq*cDQ-IVrSkk}$DX#6px(Ex8?EqJOE^x@OU~ti9!?n!O-v3x"
    b"WWi=EmlkHr8yM)<kZWGmRd=XtG|;D|ou)~>Zm!j+UtZ?;G|l$h)bum#u^jHq99EUU3{SfcnGx0!YMyc7#_x|x@|1>SWatPAf}CQ0"
    b"yfPQTSX-=J^%=MAV~$0E9B^ETqhNIp1~S4E=6LbZUD14O5T^;hvK-G>(ZfKep$vU7@KeLo4vBb+0Yw4gm;vaU6=I=K2^a~vl18W3"
    b"LNgLOMo?y!s~E0eg>(oowyZ<1L#=qQThTMIBF1r4+&U5;w7>|U4V3UtwgN5{5<8(T2eF2&?4CJs_7O)+Z{kAdMbC5-={CYJJ^$dd"
    b"*bEqR9@VsvB70&u#%i^64Nx(ZAJVRlIkQ($L26x$E9H{Fkb%o!yo*C(8QRJk{5V914P0r~(odgZ0K>se76Uiv$SWjI$`40R4&h0X"
    b"vgZ`j_%tO#k+4_W9Ap(;t&CU<g+TUZA~FPWggq-7ctW|<pMiaZ9o0gNAQfgLkp`B)9Xv;m^;{^%Fb5yaYYk&Drb3~u$<f;_M9$u9"
    b"6&EeAdCa4~9wHrLK2UokqE{*#3JoS`;2TJe<8~XMA7pMGMFwme_L~|NgvdD|(`ih4co3~)#eE}5EhtJy%h9P0dEUzu2>v)J;m9at"
    b"xh>z~=89hXC<>ByoG|#8Zn80v$F?}H`zBqdG@X%CkHP5eh0aFkK>AKCsd_?SVAAzmqjk!bly1gPj#COuITP4CJY0zU8~AhPK4fpm"
    b"iA@bscu<E-NUEHBV`viw7L*2!`-L$9m_MwA;sxV5S0IibDcYF`??i!2;W3&<lLr7XSjthlGMCHsLJ8X-9l;dR_eJp+sG>OEDPI(X"
    b"$i=ZUg2CPk1!o0yZ=<FC6HZSiCVBMDQz{rVooZkp|C91AIBsnlZK|Ki8`YaG-$GSF0HTvGHXaf!*f|=l^CMS4nD%#jtotF7Aova9"
    b"cgR%X1sg9#?a6v%r;9-hGPq+$a2BQOR7|n^1e)uwodj;W2@-ERH|^`&#Fp|f{|rA@>U3Lr`?`1Ay=zb!pH4%+s^2y);+s(BXffbM"
    b"Jb@u7O9t;-sErUqj=5_6D-1en0tK&DMewc2jzyY^u(P}7c}u~#f24|gq)S9{Hx4+6s_wdj#k!X0++B98xvly*CfTF#NV`gV-l}iV"
    b"Rh8okh{H@OCbnANHkLzOBz3Qy-PF5Hz0<vU-@a@q!M^4D_g~zXk*$d&KQ%AMk7i=rWH*|6Epc_zY+dR%*Ozgbph#5HQB-qko}8F="
    b"qt@wz=K-dWrLd#XP>>8r?bH%C*Dd|F-T0_?T3x-{x@~t`O&@tvdaAFD%a&emG%$5lD+Vxj{}OTFYr%9hD1&<fmLU4*hJ@%o)Ya|A"
    b"H&*E%>eTMtCLcL=f*T%o^AO!Sr>ze-H>Ej>U~LM`COrW$b)Tu^t1%6Ej^;`=l(D@RQ2#i#J~N_P;_ULK@v+t9sGGDxaR&_wvmBCc"
    b"Cv}K3tf*CsZ7;g^mgx1`bTFiVHM%Sm7uKE{T2H6?XfZbQ$#7=<>G<|Bj`Of(K?xV%&U!X8me0vl<k=`8UMIvA1@RD%%MhePv%kia"
    b"cP_*6i(+ReCBSKDXc^-<2vF7lT?B0mOUz*^3~I)6P({qieB7ADEUU^pJ6Nc6J`a+jk{ksW7)RX36f6lmPbFwG<@^{U%3DDn@fOct"
    b"TXJY+Z85D9pQcZ{%j(=b@1iIK#dN}j2gbs{WC>JSIeoELeM}|jaE_=OCO9^U9P?Y{a2%?N{MF?Ry0Ox6AEE~Cl^vID?R=R%1;+?A"
    b"7_}g%J%6|;x44h&w-j_&0`HFg)evqrus9+c_U)ku2ft{Uf8P(Z=A{FZ+B@`LMbUmN5=$nDIbF7zT25SH=d|nA=T=vHe_8Kcq@a-="
    b"Z4nr~X!*NSInLRRGtmB1D;Hn)^P|&ZzHnL@y{?$APx_}u|D-e;oxXluDx1TTeDUPCbOJ3n&rbGt_ys3}1ympEA~dhP^ncS~;<L_U"
    b"8md4+XCTsAdY@zg*tSM1oZ=j`DibG6%_YH>lP9I@08y~C#ukRvAYAZvm+RhKY5(_sX;;Sb2jJtvvdsApV`<Uxk!oB0HNXP^pLZ@F"
    b"OGjB~h*B&MFjNYLwHvJ2JjvVD=v>Aj4bdqXb#PO2WoixB*->57{tO#Me`yV}|K@2vz>yVz(z^}Vwwsi_;vYm~iMvGt6~3ibv6<Eq"
    b"P5WsszBlmur8!!O@AW2g?L^laPvpZBEYu|$6;BHI<YPx~;o;DG##LJm@C;KtZDGlo_)^9%SKgO{KjLUzrPw;{7)mG-4w_}sYSMzF"
    b"ej(%ks*%R~)+z%Fb~?megW_ppI!lo>RWrsIqi`j<TQ4|4Wz|Qp!=;5Yp0nnI9Bjk@hR!>gPA6w%Tuyc(C>Aqn*b8*#1qi5$?};dk"
    b"^M8eM93So#KAk}U(HwI07ZUg~#$d3fh-$^ttBao$EK_qVH+P8$0&@do4-{~VAh{7>>IAMtqsaP6$9l9qAn>d1LdrbCQ66Lcc)3&7"
    b"eK<*Pi~d3xL~F%h@E3ZFrepXw;0zCQY2y|s%%<SSUx3UUJkxP5A8?nS8w+P*yL+*y5^RT9K-jAuHmEsX!vt9|?{I(<)G@@o1mT?;"
    b"3}0iUH6gzT6FAdTbYPXLKrbU)GBG#D24#(>xe$ee0V=rLqndbq5T#L&gAytiE-6jH)u@|Fy5R||k15{hN!`jwJ5)&#1NQ-)K;c7D"
    b"F)I<Xo+jw>F2+WVzX}lHBxn)`>TJavh2`{TLc@*LH<Dz<?Pp@hA!2evA@QWfLQ>7I!hpMRbA7uVP#>Mbd9|>|ZAzeld~|^zp+-fq"
    b"ra**&D9`xF@8pel#VQ8Krl#l)T6RQoc0Lu^nBu$c$5TlyPO*i#4%%%WDeNFp>y%V+hZoBfia5zFWHj^{bS*6X{isa`J1wFI_&y!G"
    b"j3lCK_~*3|2}jgjsUj8#uFET%n`O&hp0nsU;q)#Xib=Sc)FM!!O!qd5_p>v)SytxuAc8t2`;;y&rGv1y9KEPiw=>p2@pARAEU1Xp"
    b"5zfcBHyKLTvLM+-+yu&f%SW=mYX3^|l;G7SJ8;qB;=#Jl4*tYw#Yp}vq3^X*?vuswWkl^4N7}_kS4b00x@~YplUpxGgRqZ)vca@%"
    b"ECv~K_#e6*%Nq+-`l0q@AKD=Y2s|XQiVwTyFv~$F$4j9O;M|ZjL%ey(D3Q}=YE8yL^yGSO%@|@R#5dY{F0%)UreF~xsvMB+ttqM)"
    b"L||*)FZuXUWx1B*%-heM(|o>|Yu}!n6iT_<i{5GJxRmQOt_qctqK5>I49hSIDb$|`JwhVG*g0ytDgm0vX0$-XnQUJ?>l^bQ{%1jP"
    b"j?y>P{E3w~Q-Kh)V}e`xdc%<U>i0lUB^3w^ucUqt7Y$2wq^75;;b2I{lVM@3Z`~{8;~Bh!WUjQJxCoOF@pvthtLQNWJn9i)xLhg$"
    b"8SNi`q*NKwaP{TbSonGwpGK_ixN#{h+l$DAb~|h8Gyzc79IRqQ4Og}hyGX>8+snXf|FlN#fLph|(6v@@AQ4#dhDc5Ag~sp(Cgp|%"
    b"T|2e92?=QkB-zTIX>%yAlfaj(D)W-dYbJj{EGX`78(bj-gKzqvd@2GjVjYE%;wn0miL?6k$M8tQyT&h?WL`)BT0v{}Iz=~pKI@s_"
    b"?3vHOuOesPSv$`hH#Hd7_jY3PWr?dmK}$Ns2OK%5U6J%fM(>zXIC0Hb4=o!D1llv_V@#t!fhRGOj;*awk3;r(?%5a5La^ujfaB0&"
    b"v9veVOzbaFhXm$_c%{gLPIyNkMruviA<#^b#i0z}%_2}CMg($s#(mOljc!dS0I{t7FKF+0-&4jOO@>KB@WPM{lR_EY*17(r+s0cZ"
    b"Y%N41fu)B;h|-M|qjz5-iX%>hdElQ}V8)O#I-o2ZTy6hjtIX%GjzzaDAk5P&WlL|0g4Bnlgqf;;a$_bxxJiX3G!|n-$FDryCRxfA"
    b"HyXt-)b6f7Uf+DV){-Rf45qe&H?iANH_2ceE~3*~V63TwZNC13hB2@8i%Cq`#(fA7q{nN(rM#i(43<{k3{syc{SQi-EA1?*3C4@K"
    b"8I@vJ0*95TdLs-WCP6+iL+{ojQRNWT>TpwO&Sm9@rua)lV>CEXh(4zifvFcS15YEGl9|0=XsG+>-dyUi)Z0DS^7P(Cy?OJ6t}*F)"
    b"xqe;0ygAozx_am0YvPZf@PFB8l9JPv`Fppg`BE`6wSJ%{(x#|E3A!Qz-k77bO002YVV44tvqe*{)7C`jZ=R@+CR!3To0!xM!zZ%Z"
    b"e!X<;CFhZw7-;xR9f-3799e{dY`ioU6Kk+bmJZ5HFt>pO1O0@SIIQFYOpn0`3xr~zx^x=LN64RXFGXD^BDnQQ*_YpJU;^q?Q7Vo0"
    b"c7d$5u`(4KbW!n0oq#%m5Hs;XDs40a+k#IQAhyOB=0*6vuX1pFLUfGYAdGMK_^kF*tp3^h$WJQyUDds^imx<_AXn)B#>6h~sWf*="
    b"Q5sUr|IyAz+Js~yL{N3Q@~99{p?IrRqSQc)N~K_U@Ar=-seW~N>ggz+WQiKQc(NdIIWZhGsbm=yb6hxiNM(m68cZe=gGIS?nn))&"
    b"!mlskxT^vVwvgYH^VR(3IKQo(DDA|R;jEMklN+Gf242)q7a76NVNy^zF{85R>L6}XgffI|+}XQO@~65u7}pygVb~)S5Iiv-JtC)="
    b"%nB{^(S}H5*0`H<ViJCN4Rzm8V{7r;-HUk>777dsnSg40lyPh{MFHW0l4>Egk>z2mJHhPe26Jee>=h#PD3~`90OZVFIM65Pe`GIb"
    b"C@mW(g7Zxjom}zu7!It{>AtE6*4an}gtM@8=w^z^KVGJ55bfa2=1^|5RW_O+dx@khfQgS&sX)SWwO<q~l&|r}_Ipep&;M`G)j0nU"
    b"4BL#BK#_5qrEV*VV;72*z?Ok!A5Gm;r$p#5xQLrXHns%Gx>4_O%(QUgK#IIy7zS?_h8y8mrd|gyCPJ(U3%^yu9|fd2c>S<dn=TT{"
    b"zH)r3MpcMJ_~KOQ!%cKf1EBl>bbqF6?m4uh7LSjE==xuwFftK%h&hP|uJ5{>DQ~U#WVxAW9T^&Zwq8+cJFWdbEtm-fL&uc?n~<7>"
    b"4+JYBm}E+vhh_Gz?r&bhWQ_!eayJ>tMg20XwO1lDuhLwf;<6K0TZv4);;?R$nhQ9|?QdOeWm9`TSbUppDIaM&9T1Q2iw|OJ-pgbf"
    b"rV^Q(vIQeAv>a6G4r301yRR;Ma2NCY=Jp0)P^cC1nlBq#JS6Jb)5p+abDMANoJnK9uA?;!7z#<9wUqE8ehC_A6IvN_6Vo)|1a+Ia"
    b"FI|<ycVk2q(_E(z?_uF3@E{115xcqTdbjnXFWudM`1=*WMDTBmH{ke5!$94bK1ii4iiRCz_3<H>Vn;{Y(+KE)2xDXKikaoi(1Rpq"
    b"gbIoaRo~tR9PeKRT>5PgSE9-%5&hafwFuYl|9w`qV1-h`!{w01wB$oPg3`SWA0&rb4`g@{&Lbt#T3{fhhZt*rxe?1V5`Ni#rEe#k"
    b"P!(!Dq@Ig%taD`+H#cAc_Xild-VnCVX=;qydP$719bMdAOB+PJcUk}3+R=|+_$ur;wh?s#iNG4}-ojz#OE=eT3g#EQwtC@oa-id-"
    b"%nwLmn>fJ=u9RrFL$V%z+FDddbi@yq!_?NYu6(G<%-ONIBJZMjA`7vnT@>buzMBE9|FgT^S9GcS4bLs`q5b})gn$(zD8WVY%L&dm"
    b"D9&t@lvqsdHMX)kHWa5+F1P2n>dj_XhkEft3D9hjX_ls)Xo<3|u$oz(9sg|;snU1Nrw)q2OATlIPt9$&RR<0du?W)G?~A6_Tc7?p"
    b"W?6R6(PATejJEvZ(Z&yyIDJ%D7npArl#TFhpfq^@H!t2lKat|zCu)EpEWc=4`4%W@V!eZ%zxDr#`4i^*`G*&e(6@}syo`IdH=Q)I"
    b"5X$7_yb&Hml2^_QRMyN4IAu*y1~Z2Tdrfk@91zL;?4XC?9-4>!v=94eAcD*l<witNjPm8a>>Y>$O1qvlo*Prl1LbP%n&t|9Ean!u"
    b"`1HPB-(IwC+YPPW>X9xh=RD5`88-YUDej_q)g~!V6HZ1#Z6|E92lm8VVj>v<tkATfs)_F-uCCfQ>?@Jgu1$+VLkpuGt=?=<TjJWG"
    b"Z%zy}E<(H9rPjT@)EqcAgSh%=!r5k-BTyW33Fm6-r#NmqYV=dTn(Y^@3A;rfPv)rP`(c_3C6OMEP3n#_US?6gXGf`cWz7e|oqOkf"
    b"hrm}&OElZP#?AG0t8uG(xlp0e5+v&g6&PY%XP>rcTj~*>t<3r0S)crjR98)?iI|r>F}k!fzt5-PKP9;(;CGIB=HOI0Hf`MqE29HL"
    b"bcsg4Zr$kT@DGS5u^r^rjVPyohUyLd;#>R(ys{UOW&QXHTPH=}83PUJAk^O8^{U$A%Em0OeQV`taNNZ>1=u35NPJu<rrGizb>Z}&"
    b"kd11pSk)GT`ATP>32d+Mx|+wByfgBlDV}QRh2T8HI-Lo<aE_o$sqOLDpRD0(qD{@wij>e*xhUjX!L14n{04N)9#T>@({R>HH40MX"
    b"gbRe;-rUwN^~?4(tn`0s$%4pVklua~O@@HU;;Benl?zX=XYI>sU+;Dpj-E_gkp$%~DAiLDkwcEZaRv>_<X3&u?Y~s<-At#6kB~o!"
    b"(&B`IuE`hoC*G08Ua!P-V6^o|FTyMh(^rg1sfLXOUprG@`-S2|#Qpeuv0jP$W?o=vFSR75C>_X`-ms%CqL-9qd#F#I*fm;bN0`BL"
    b"q8j65nn0gyTW93yWYuXtnM2VXKaT1N9si`Qk~!1?2MdX<MAb#y9yKR~I<7+>qb~jddw4xYv@8q=$hA7EurY)+OlyYyzM(u`ytl79"
    b"m#wSTHS*(#TIj^6FDB0~sY63quBJX*uS|h!yxW)lTH0eiTRN_4o%VI+vh}%jsWsc@ZCHoe=XSGoqkU=L!gB1nKDGpY4&9b=or|y1"
    b"nRvi^9l37#_V>>?haGEvwzP(0&tACExy!gp9@h@pyRFH*!_75=A=WS=HsAKsW45x@h%B{*HJ5jEx6%r1t{p<3xc`!`@Yq_ha}=u3"
    b"pRCm!1fxT?L}m|ngxelzpP?%l8RJrNG{N9N2uRZ<Xn#G*buKS+a@I)#05(V4{_Rz>C-!~~P$SHR(N=k60yV83L1feHJ_Y#(sl-^U"
    b"kjk(x42fU>BBok}ZX)@b&f#3k2VSrMqy%U~M0{~5XcUt-U}9rVxflpBHsI$`Xzh6j^ui~5blRO3hZI2nLO?0-d7m(&bvk<IQg2;1"
    b"YXvk<M_0`3qwFwj_8GV@jACfaDC7&3`2>nA2l~=}qU*uH)gMi~P6G|gDg2VItHUpKpv#p$(M=%4NHK&9JW~DW0?35)iC;~nym^dx"
    b"!yrv07mmp7N(CNw6`%=@7?oge;z~C>=uO14=ZI$`i;~N_SBdvY_qwz||L0Q=(mz2Vom3PGaarQV6ly`)M&*(ahSKAH8l;T0_DELl"
    b"e#ig1G#BM{K}$yO=FW3xxr<)zb1&Cy34TCWV3*zQ`B_hUw5Ka$?05XfTaG}aBkDc5T0`S$^7v0tv?Da(f>)%dFTsPb!f^haq)1kS"
    b"lsv*=*dF1vN4Js#{8c<YrsD?1&%qYMk+_#IdL?Eh+GwDnAmZ83^gT;!BCG>N?Aw{f8@Y{SiVHM6WQzcc0}us$71hP&GZ1oZCMDgw"
    b"*ECLa>>%IT+I`#&EQ-+L&V*YHA5H`7IoL?VX*QDW_{Tc&#yZ(LR>5fY9qS}wtc>_fxYf9^y38%u$U#i6jLqQG4ue*>_LFQ=q6h=C"
    b"3KxiEu)VZmRF?{e!^Bl(KT%Zta{e{CYL(<_^L2sIyb6Wm;y(9ANY>uLSrRzOh!lItgmXq;I1GuMHxTF*ddyO+=3z3lLc?tMC}szs"
    b"y#f6*Cr&DMhrsubj$nrWiDw~eFf&&Z;TTPOsfgRVG@jCQYzrG+VOIByI3!UC%F1G34hw#mq~l`-*oKI?0xvxV%o0&Vn3aw}$5vNw"
    b"Nk>PAwbmd}=6o^&$OHeWxcK`R?F6_v{BODjXx>S~dLVvix#_XeT1BChl^gKD6M}UijAM3QAe-YfKH~#%qN*nFp_jqRd`=O`lFA|#"
    b"2Q`70YKbbIjgAY2K)pxVY4Xv{VpPnR0a|$F_WkH(@t~K%Hn{Icx<oprs@!Mt(R4F9h5L3-_i(D<yJL}~!7JxuQ4}D?t@5yIAGl#D"
    b"&eI{VhF~!<9KZcy|C#m)Avya)(Iwq@fY7^~p$Ghqli&*&2n8P10*I-oE!E#5p$^LX+uu>`(O2zp-)b&3J%k3dv%^5mt$nHkJK}Fd"
    b"5AHX&v3EP6P)B>j-_*7q18uo*rFO?^BzYjWo>Pbp1D$gMrvq^gU_KJgP^5T&D2Er8_Tc=5VPecVUhB)SRQP0IPwizb?`KF2+6B?X"
    b"$gwtjLdq5BoYbjz>z9{sWF>(U&pQ;6n~#WZXpZnu=Hp7P^Q>TiK7vMpZX2sYwOgSC|H>>O1`8Jo4=(#H9PgIKdg2`E<k&+NO%{H*"
    b"hAJA&9vrXnkjXMFE<~S0lY;h5T6=cGE^pFO()TtYJP5?no>%NytHqO*l15wXW6&(nJX+qtryv27xy&;bc*X+HL8?@UX53c}3@N`b"
    b";+fq@(I6zA&{>kqivlvlE;;6&egP#Ug<JyrC~TS0D#zqA3S-Zh+1@Li%LNAY;I}N0YC2c$feIn#dnyzm9|Dv(ZwMc^gRp5ybZd7u"
    b"2nRo97$y;jb&o1Y_a!{QVUuBrit!Kd-5aZiw8kIMR$Tp3R2u$8y8>E8lQ%d+;o)p%VGtB2Qbus_6o&eQt9tJvY7{)OeTMODo?%_h"
    b"U|qPg<F2UJ59#2eLO$YIK_Ox5r%5XS{~|d<AFj}l#4lbxF4%=UW$9={$mW$J1TX+iWZ|OpzP`fG!NRifVoC1lf!yqZmdQ?vyQ9T}"
    b"lL-ripB#w+V97YeH}_8KDnlzwJP~!D1B|D?#C$_j@&zC?vm}zF&u&u5gD^qRkvQ330^Jl&DfSDs@+%6QBEAT5M-D`!CCd~+zTm$@"
    b"^;mtR!5AH&UFPowgH{jG?pyqFy3cvwrq|R;v`28g@cA}4NIatpU|&4Q!Fov-jIe?ZNtb|}af1gOh2f_7@w0gR=sg~q>ar>n0~;+Z"
    b"9tU~n#0+ZR5Fpmey`k6L^E0I>aUsUGCh{&)>PCIOv!pS(z2w+Cnj0!;p!lr#116HbD7&y1cpa2XMJSWx1-wAcHbqe&x^9GCE8@Jh"
    b"iP1=qLAxqAMHp)bv|@hESW<o@PnlOf!6|${(oIx73j-~2?tVqinK*O579--1CN6sJ`w|xa?0qle_h!reejHU_MUuD|@!>6^ig%Bk"
    b"s3u^__1pGU`}$mOeY&e-q}iU{Zno-|?QgB74%DPe8H>Z6{^3b=q9YcgbYGZYIwb2t?EC4L=9)sKFVE;gpYLkGS&@gA6%GqM@(Pia"
    b"?5J1|YV(ML1p0J!WU%Jaqp59B0P{#O9#~8OV)P@(=k+}Q+bP9;rr6!6JXp?2t>&uYHTM=$%5*9ViWfyEI#$FO8-BQQKEn3g6=ZQy"
    b"FSmncC9-vY^NFhedj$1}dt-fKFRh>Ue1#vO9{0PYJhC!$NTSk@aiv+gf+03Zk(8*aqm3v}qB9jIO%IiS+)`dxwBR0@sNVY|rnFCn"
    b"i>gfbn+tntEZLv-0u2T9dgHeJxusv;e2Kb-TTGrE8ny`bEJ!*2%F|lmYS4Y57IYb(CcfHgHgt3uL|YaE<gauY;uM~ug7}XYct-Q?"
    b"0V5T+VY;{&^jJct4eY{m9gf1l>T#iqJFlU>7)*cY;&Mx{D@8}StM-JWDn&LhiMyZmweTofAiD9@f817Ibf{y<0exutDl*B&-M|Xw"
    b"D3vG7a6L|osQcXNw$bgn^;@fPhmYg0faR(cIOFJo`*D40z}<2aRWGcu_cRqxk3?V6tZ6GD0=kr2?jT9Vpos$Z;%)UF<%2<Zy&G-s"
    b"J{wJLVMKFIRtaoa2}0WHG(Kq!&%dDEexsp<X9o8-O~fAUV1%c?5FR%=n62J-7P*M{qvm4pyHczu!iqveXgyrWS5QLhHrvfKL0>o_"
    b"W9Gs!>)%l9o10HCl=I&Ew&FUG3Ir2vK{wvOi|$=~*B>A>?S-85f|X)E49$&`CE1!bm{<#O|K2q55R|~I1`D=q7O=LP2tJA(7HZ$&"
    b"Ac;fCYW3+f<O|DpGUx-F)!ySwYrnNSp5KnhVlqY!oRL9aKeQWksKUGd>67uy@j)`=gzLNTZuGjGDyAmzns*=fI`wO|5a(ymt5>u_"
    b"c17-U%r7IFaGy6@z4rOFjsp{ObFiOP9+7kOtuIBzcP2*h_$0D`O@YWFUk#jPTpX*7wNPHUK+e$X+udmN@76$wa{Z~@SAhP7mW~1Z"
    b"bE!4Djhsli;HI$gP7?+vZOAx44QL>u4cD`U(vGnP!kw?A<p|Co5KIpU#??5Y`Pj;!ND`t^K~hk{9(gAdLL#27=mr}&84{q5%a#U0"
    b"L-5B~9NDZbCrU~@;014@Q}6W>9ODXKvvI6=*XooTt-^6)mn2Bc1qqVuV*o*JVhL!~z>9S>!U-j>p#gaQV3NxA>djqll#yuqtQEB@"
    b">x^+i%)s=gwgI^tZC>f7e*$HuRzJ&BCcwx}%ncU`9_u8rvcEo;-b%FGObpp308csw-#YKMZ@=n|ix&DM(VhrGey`mCNuzNAsK6aE"
    b"7?It}I07^5CjQ`=<1IqYUs_{uY79)YV$YM)fT8I)V=EvGcRg&)u^?m9`|~tJXHrlMAb_=o@??pu(4-(I6ZxP|J!xPtK7%~n6i63Q"
    b"CS|m=`hLY__M)EkTxQbqlq3`sfWh;VstD8-ccC5Ah0Be#J}iVu6&Y@hNl65zTACyD&WlKM<g#of?H6(i`T0noL&nW;%O82)k+)Za"
    b"S*pDlhw^$|Rt>7CP)~>9Qd4ec@1h)sV+M~2ZpeUsumpZ&D#79CHkuM*#Ps;D5^;pei~16Aozx3FR9&$Ygz^u$y}KPmMKX2wj)-_+"
    b"O0ZpZ%fooP9-a>IE*Gys#5FWyjh|-Jl<;zv-Q9N2S$4}GZR3}+btbh~H<}n^qTInX8J8Gnby#Im#XBaB{ExD#h8t8cbuBulg=tIz"
    b"9+7|2-In99jtS)`@rx2Ig#f&#&Z^v{Ko#narq*gTRX3ZMkxCfXGDw0i`K!!gw)eS_(?GdmW-SpT<R*5oQ$Bsx5~>vbpZm(-iMW(T"
    b"yjP0Np_X8I0`ot~H_M?#xiVq1-?3G28^Jw7l1j}_dy->rNroi0&01(9#aw>4XV#ScGbW{!T)Q>@Qci0webxNr7B>kTHLRAv<;@Yo"
    b"aJNSK#j}zZGi<MvRB?NuIIx-Xp~9d@##5r^a_mUXi{U%YoUNTC5i@*9c|plI<d{A31k7*>iVS)D;BlT}{AM`h9md)rA8Tn+d`{j$"
    b"Vv}0g8eS@3h%&m4^r`5T*utX`hV;Ng*&RD2O@$#axfRK%Hc659VN41`V+G=CyVyvxr7<cx(^9JKTwbO$N=~Jrm`vL;w^$$G;c1E%"
    b"UqgaTKq@0p85-crno$%X%!?#liQMV+ACErV*3b33diPd6B;||wJx(%fnA>DZb(ipqe0Zk<y*r_BYp^T4KFL!8+)|$JaSuU&bxaX$"
    b"=MY1AQ`LwTNk<l85DV|7c#j_aY8n5E?tPr-cX9EARbyt%Aq)^7N0f-D{tKFEyS_4Ht|~GgJe#Yk(1VlPM21%gIj^y6p+gQh*@%u@"
    b"Z)X|p=ppEnH?t|q7v13JBVT%nG5oO^En7HKgx`@Poo=Gdc~n3m;9{xR3a*Dr1lmQ!`#6wDcg0Oj2Ncdd0n9uRPPs9on38H%l^~IF"
    b"{Xne4q<S&eZVD?nH*$^_16<r<AZL)Fb7hEc83;^i$z^VVfaAD0(J?_9@4w-suoM%F+#`&jBNd)koPf2Q)Ym4ev2ojzZkcp`b3E{A"
    b"{t_a9`S$9f3{)=$s>>+4+p5blP`zx#yLY+a&i|3jr!h=!s+!+aPX0*y1E0g2ydMUhj;$bwA_&1?e+UW)!N5rKw<3Nkl>SKjgRaAy"
    b"Q7Xbpk9YRsKqtp0kJ{Y8bpTbdp_AW@@W-b4&9cX8a+f2V-*iL`%_g$Q(<KCE5QLYhFj&qo7N%Y^xTe0Zj4|?H$DW!#z8)yYdz_AY"
    b"oY%VN^&2eCK3@yc5Jb8V1x&62)ltgyY6di(=*H)5W<G5ALu`s*jy}B?t@Td(Ca+Nhm7ac$1_38pQaEK!?Wa_l-gSHU<~R_TOH-WF"
    b"ftg#dAurd!$e%z+p?EYH=*E;`A!y};&_ABrKJQ64XtKwP(cbLs+moo6;LKl>2^eGs2AT2Nr-fU{m-Fd}NHW35lpH~{MpmfNy&tE-"
    b"+%zkrmoidi*wTYo2<aR}`Z+Etl5OHEF(DzSz1ie;f=Ls?5#wSupRj#_x}&+V1i~#VFkqxKObLd2sDR{$shZ-5O*fd`jpDgrNxzzB"
    b"7!&(JoU<aFu>E^G{@J>{myt3@=*xZ%qAEZAS4}%9=e3!`QQ`mq+&eSqC%eSlccj9Jo<eRtfzcIVj)wU(K@hSF^(Q9aMM$`I^AdPj"
    b"F6k`mOTqPvR(I_mO-h$7WF}NFz0qXm;f1v@$?Jn-Taq{oQkB$+WFy1_&e|O6T}^a9$7p@J=lmM$hwibwY=rB2DpqXc@VKEiRB!2M"
    b"+`BM|un0U0Mb2;^>?HpX;fLkkF7D%y)h0|t_!03u;JuXVLMdFZP`?OA89tJvd?p-zzMpkH!-61$n4nk3=Pnehpj7<g^PX?Luu}Eh"
    b">(Ot5>;pNO-^g4p13^4~VL4Db%HsI(6b7<hr*VC&zi+oLG5zL6Pnc(lcp&1oD;wc><eMJX1}SEMY`2(FUF5enS$K#xcT&p~AN)5$"
    b"p3!!YG!74cz%kP2*NF#jb|e$q0v>NOD?1ak?m^XZ5=C6sV>T7Y%IifI^+vB4kh`5Lnsitw&p%B+th(agvc(`Ny1z)%ra&7ZzTmBJ"
    b"T`UaG+MOfOxs_|hvR*hj)hor<X?9ZbXI%u0oO23QQ{H1=gTQzW|4Nnerg&0zX-_yd8!Pf77T$b{TeRyM4P0}$M%9B13Odx7-ZLP%"
    b"Xyix9O4m7_MJXH#DkjjT>5aGYRvc~^XOI;$!o3)Cd)N+M570ptmlGO9Erq<(f0q0pt3YLHATr{ORT*PYV0agKojA78MfzXIud{{9"
    b"@ricvGp$i%<6=1rcmuRS1-Buu@bT-{$51${H7PdAcx^co6r^S{mZ~v-X4rgg>q^d&fN2?7mIWp+=;|4G?Ox5m918=owC2tCPGd51"
    b"7{?&BC~<IRM<rpGBm)uJP*_KLu{Bd6=$X8t{8K5dng~q+pGvzRyEa)lJT;+nZS`a`z2L5j-zQ7cl+95XXR$jFzS;05p&qAUC^(WP"
    b"W(%_yI6m!*^~0)a%;W^2zX8&$6)TGkX10Qp41H9uk%@+DrD7h7kh-J>Mc!zid$o!t+!0syBG<Q9E8y9MleDO#6@i+(J7j=ZC-+=q"
    b"K6bI@M+ugB_R0Ws5iu=Y4?i;Wt%NP{v6YS23XC%q9X`wTv49mId@M?*CxrB3Svpk|%a!P;S;C^9Tm_C#T#q+$VNg8au)yE7XYqYo"
    b"9KEol;5T(HR#M@u+BGI)wRNHz5t_#}D{Eitx7~W9rDmf*b`oU~6<BqNYT!YfbzyuB*s#m{S}=yICd=r@TEX8)7yB41Lb-H=%_B6j"
    b"({vHYJq_d=X%Z}r-BiOkVI>xnCt|JU0*yRwYh;`09GMLYTQCx_#O7l!_c8VI->l1mTW!ER@78d9o{(Ivgz^asm+E0DGTgUvmdXV0"
    b"?0mU=V;kD3l$EfAG@%gyg|(#_U$~)(;RsDBlnkOqa6}Q6G#S*f|B8n2$akV%vGGAP45<(&5IwmbU5ak~ofJP~T%u9Mq{B%Kn5I1)"
    b"hK(jdM}3hEH0c>elv9Tl_r16Xkk{0eLq72FCAFLEGnDTF`o_z1tW6?#FgYl^q<4yPf-{S6wfG<$sFog_XwL&aBQ4IzfvoIpTzIup"
    b"QxCEfHB%(;jI!PcAB<eHl3Fd&wt+{EJw@6B5C~)gAc2jv1E|0g6~%5_>&1}dQ5dZNQiX@rKq5nzM*`Ss92z6C`zrY1;FBUXujo5Q"
    b"EkzYFOLLr2(xNK8M%SLrEL%s}*OZDQkuj1lovBecp}P_JYn&G<;Wk`Lgf8IsQ~eSta_utJ767J|E8Y5M*jTT<G*A?w7q;B%;AL)j"
    b"@sg$CpRizp?#<O;BJO=d=^K)H)$#*Ac0ZSj<SIz4C1~+fOqcidUuIJ#Za7En_$A~QnoQlf)>1rn&s2i^?qpU8i3>sOYKMde@*M7d"
    b"*1PqqeeGV<(ns<e+PtJ9m4os|R!mXkDyh+LIW_cK70-KgBmbye$&<Bl8;&7UjZUW+oRgznv8gWUL~u`E3db`i<x^ZIlfvwFkMUB;"
    b"az4^$Cn-&G_iD$WqCr>e)$%!t&#4}6c$KgR0t4ZHHv@CAQivvI$KSys_B57JI0!QRM2O7`6}n(Ak!@^YIYiVo9`X)5ku#1cF9UwV"
    b"r<<;4Dw2peSJ3J@_#Z$_5Gm<DJ;Z<+jIelX)7YfBYRD`mI97i~Ohu2)A@6S6SFLW9A{!J=$YB*^WwNbTY)V#?lq%zzYRcqP%Hk5j"
    b"LClgk@+~YZcckG_CFx5$F1ANhGsmzM+8ce+O!Nk<-kZ5OxX8eT1Kg3pL@4uCXk6rVYoN?OSS_c-{*&?s$bXrdO7n}N^1>OW!YL}S"
    b"xt&PDLPt^AUnpIY%iuFuE|trb!)rVsdj48c1<!!!hGP>#+i(*Z(|?QT7A1?ld&iRKuSvX{^90*WA>8^SSzfT*_3m9>N>0SDJ>YA#"
    b"{5CPnx8bFk1b$UhC%HFZI8-5j4L5j;7nA=$3ScmgnZyxQ!@IYm1PWrWu&(SgzK!jy#BDPjmc#atwSqk5l>(0x!7!2NW7N@j8z;rv"
    b"_F#(6aCXiphN{SD-tt4ME)A`^<RZhH)tum<3Xfq5$gCzydp(|LL(3S?Z4AI2*u)950aLME%PFGHQNXMjX0+xmtBCTURmRD<fG(@M"
    b"7mP$ro^o!1_}gyQ^62K|IWkR9h3Twd70$xhLwKWS4OvugZsao6CL;9~gPT>u#u9Ftm>r~#buz0>!lm^7esiv3r|<&ooRr_bEu0{V"
    b"q~-WYIYY@1Z+}BSW?1|SSW9~VEvU<bJVH>~2EA{Cyy-QoXe3Bxfb4pbX5$FpQ~7KbewXAvB6Je8g9UfT^1cFNu?$7GI}C{Cf+)vg"
    b"ZwXdx9KLx=03KHVBxnDH0y8kK*zON)!4Ml6GPohLus4hzv`&S_crAM#aIu1J{sq|_a5Mhy>8*KBiO*N%xBR?EY<z$4j`*l9s2qMz"
    b"rDB#<l<{R`zUvSPLWK<WnNSX;F$CztMTiV3k4t`28gLAf(I`Bv@OBt4CSa8ew-8X;c%8H1Xu{K|q5Yz3!YaQk)h}$Onuy3>v|24G"
    b"n#MSgjPYdzC&ZGmxxxnJ`5r#*K%k-rf|0*MU7KJ3vrP_(r@KclDyAxUM1U8k4vL|fV13dc0=%B~;jdApmtK<@LXw*=?z3oucCX0-"
    b"NVcVXK79iJ@~L}j3*!N%evL?E6}cu7M?6RuN0E}#t|j5@<wA2eS5jWE=^PrU`_j(`{7YVX5`-c7b!dP31iV|O6M8jjFQx-oW%;PD"
    b"OGRdKyX-ZU^X09Ym;LUn*Sg*J9NAMH5vsl<#@2jD&IYhc7Nz|--Pt&Alm=v}QZ`#CD_e)=3qtXRwi%IcH;>x@z#QCTi+k^}ML5ER"
    b"BtZ3OC0dJ-`|!T8aQt#gjP}~tMUK1KrbtX4wyL3Auma|{T1kYHiq|}e%LG-K{sKlCo7PiwzfHhkQ&UHAcX2%q#?BkI1!R*CvH+oQ"
    b"jBt9&zL0}#=k>wZi=0U}#QP(Py^!|@{4(~FEU-p~R|RlWI4#hDUFkUju9tGyeORB5ivNGj1mWb%=I}a(oX5m4`?AGO`$jKRr7fzA"
    b"Dn<9KY+IXDte@OtV1K<@p}7)<Qw}mWYG)7i8k8$nWBEsXEbuVzf-w|a$Ys1YCA>wz=~T#V=nauCk&^G9q3h)r(;Aw3OUvHfn$=e?"
    b"x~&Q*KCU}=w}ES^nAr~BIQp1moX(4>B43q8iX+aTEkmZzjIu{gk^<A=T#>yzdiqXbN2KJ&bm12!4s%c9F#i;BgdMP=nW9%@Z-(e&"
    b"aZo?Q2KV9!A7E}?`>BJ!EH=8EUT}0Tp4pdBGYl_G%72Mv?!`SlLPsJ*KM_oo>$169y>;1Y+;%bS#lAf5z3RJ)0U%&e*yLtP{;k5-"
    b"6yqSP?&|f%M<;vm@47H_Z-YhZz1V1C-ib+uta2Zu)#I;{LdkDx5@n_YFJ%~Z&e7&Ga!I8V$|f(<RC!Ng(mA=1{3Aii<^V*|p`nE_"
    b"U%GId@)Ch5CI5)%Oz_pJysv*1<koQDSKUy=2twW~abdOCQY#b|j?K0(N>}I=nNaVx%u<5NiHdB~02mX7o>k>Si62EYL&SyEl)~a!"
    b"I<Z{O=NMRAeJP$r*_!cr*;iUTOD9Nd6|vC*CE!Wa%vi+%4u%n^W))Q<r@5C;zPzLH@=gNJ^;_C<hWj=|QEH?}z-hstwSWAmK4#tM"
    b"3@M_`AL&P=PQ{lH2!G}zQ-4Ga8(AX^TMdtgj$HH|R}-q$06OT?x1_KPJ<zw@74w9X8<$#7JQ6h%l1sv(Xg1Ntp>cC{RljaZM#(`)"
    b"BS0q&``TE-lGr4wN{kGjP9D&M>nfQroPlK}fXd7TW<N+o8EoQRvw)Or0X)=3F%HkJP%;|D($E((Lvdb=O?tOLTiJlQrPn{@Z-aBK"
    b"y<E{<<w;pH9E~Gh@%IBV#u%;VgOzPhDFZ1Mo-Wt=z!<>U%`NXfI?z#1qc<+<UA=q5wkFUpY|k7fpzi*h9gV-uUXP70XQTOP?zqy)"
    b"6?3nT>Sy)xsB?Ohn?2QA%}FIUe=4^wp6J;P{*}+pu!(V{b2hHmJ2|Z1JkI5E_2y>w>Bomzr{2sx9nW4rew#OQrSDfiuQsonPlL|+"
    b"Mfq#z{M+o?_n+g+Mg8fjS^3$iG-uz6*WX9Q>)h<KT{%7)RK6^J)W<i?a_;f_7<y<lzn>m;#^uI&b8~clHaWt6zm3mk-|)Y2y??%0"
    b"ofcoOa^}@jxqtpt{`#|AAI*=CXsDga*ADbM`u_A4VE!uWb6fBoik#Pf9yM_+_4?D-&hhw)>YW0BjI9sn{oFU}6MSmsa;0+Ryw2kv"
    b"J;IpPpJu&&)jTVkP4WGF<MiuiPQP>P<YpVE-fWhe7vJk6c)yu_eLBDT2~C|9e_n5jHvqS61c5ql5^zuF(9sosBmmE5old3lZA`_U"
    b"a_|p;mtgWw=ZXGYNf_!4Y=r;6_&IyMI=$J<pXyi_V1>Fc3Fq~4^J-JBUwpr6Hpf>#FUIwY@z0~5=T9(AXXT$z^av&k-~a4<uYYZh"
    b"v3+Rp=T#2hL*1WLA6{Mjr25pq0v~-p8$W%$qVX`C1S@^NqVXaA&bWW`s%e&1r{|-36Z)h!pX!~>?AsjvJ;KNHJ~VuWv<7pIlmL_7"
    b"Ikt?8iT(AlT(6v;+2;Ag%8lzs-yE3B^RJaUP$IQ;^;9=${Pic3;1?fnzRmg<6X)CdYdtsnW&yE`EA=LjSN|xtK0U8r_0N9-sU16C"
    b">o?~=VRpYcH}&Qdl&e6^O8sn8E?x2Xk7wVU5x_<GIomvy2|r`%Xa(cWVLAK{XwDR$q5XAk1>_9vZ)Q(r>SKIXMw+7co#WZn#JbwR"
    b"_)H?+v#|*iOlUm^<XzCCujdy;%hX1zQ>h1jzT#XAolT`l<(dP)UIhqjjPv`1aMtnt&#Muj2<QI^aAp#1LF4eR-~3+YdH#y^aTON("
    b"RDVn~Rd2dDg(+<^PG|BxHCiW}IynDL8apl43*r^fKj8EN=6MD0VfZ6>IvjKV-{$=R7CowO%1;+W>tC;-O;}T(>KA>+BhnkSMfBz5"
    b"9#6k)u>KXy*Ez1aCc{tfo0V_P##dU%XHQR8H%L}MwlGxU7j;+=&H4ZrhD2Zq#+`He=l$jwn8I1*2KeI$KP&umbk_Wmdn}i4>h(`I"
    b"7eD#^h1Ht0do9GJ+4)(?bqLp$Pah{wx1BmLrC#1_oR!<~@Dr4qw3#P0+LI?(Tfm4W<94TBM+6ujyX6lZWRFnv<K)Me546<3POp3A"
    b"7S7*?$y4j>37J;;tlljLiQwCZkH3!^XO%VpJ#K$&jO|ajUfXA_Ph}W#eSTgaw>o3!>#Sw}{-M(D*gxvc20*oZ?m`D<yWY;7HKBgJ"
    b"-D;dc#d^EmqVbs%n2J%Gx@qD18rMIy8l5tXA4USlqcOZ|)yL&t^ZQW)$KRT?azD`iYE%EzXdZoReNrGj8~-?0zG8KNuguNh&-hc@"
    b"doB6irw07r8Mlw1!l(24r;4a+<G958ABc0HH3W&@0~*fZJHBt7ed={4NFTW0eIlakKs#qmB03!J?;j;eoK@&k3t_9<&~LpBZGA-;"
    b">e!#vws5ZCANGZ`-uiI%>FNyHt^-b?+mHAj#{_>7DcC+@%f$L;jZb$M0859ew~x60Pj~N|<vW<HR{eXsfmGj~e8PJ8{sw@)Yke;x"
    b"QR1^++iD{!pv`g**8L}hqk(l1zA=o&vI+i16ZtrfzkPQOonU<d7xYh~MO;|#>*IX=JJQv-eKUS);QKcB1;y)3={Pko|M27p{$cyn"
    b"1+_D7w?3ZH`~e=heIUg<F}_BJHs(6;-?H_A5cvrj|I~iZ?Vk&nfWGRV-k-H;t~%pSa;}c39fq$(pJ7o$8$E`r{^R`w@OSp91@v_X"
    b"&#+>>1M>v`3H$>7@pF^v*Og7S_d)LOjZa_ejhi2>vm1i{0;cL>JkCuJbj0u_lGOkKhB-Q_Up&{xu-C$HU?~`bZtM2>vVL~+0}Ffr"
    b"P+QNxuT~!_2;c4M!_C*#hpSJt{yz3TBl~GRfB6p3&w-U(!J6qd`aghvp6@1~2zR&?ab6I#+YiRo<iknpVtkgLT{J7L4)B7O^<!~S"
    b"zH7n!UYvilzBVrNZESx5yZ~^3OHI-rpyNk*wixsPe-|Gvd(Pqs*YBMP_`LvB-L!98>vkQ+5B#ZxScR!>POetKKcLh4hu^zDK6E}g"
    b"ZR9`gZn=GSR<5^h8=q#E13-HH`}+?_7Wgshr}iHQsRN%hi!q55@i^N*DT|{(q|}=_FdWB3f!UlVeFai@pIgkAD{wZad(FzGqG1P5"
    b"OM5=X@?$sw931>-K)S|ANMvh@byElA7J}-F@$`8y!AwMyt&g(iViMAcHJ(i2pR};Ri?=Z)I(Or*CJX3TdYsk@1=Nona@7N2s$m98"
    b"leb?H%b(^+Md5bAsxDDL{0cNEv^f1lBKzI8=1HXkw5dc_dJF_otf1;{Bhn2jFb8}dG1uSz7+RVp9GBK}$B&{%%dz@X=}sWCj!`a`"
    b"<VHe|PI+m7`)~QbZAPQN<uT$ICR6gap=C6;MwAO=2>j?#qte&w`K=4#ma!JZKmq)v4aA87Zp4U?0#Q3kQF3%0{i1a}m0g-}l6{0y"
    b"*@c05Rmi(PrzOx~+o33lg<>(Mw1@G06JZ>o-zFaHfqqU{SHP)R=iD(Fr0Oekvr3wCSSZ$fTob3}RMuI*8C_@vFs2U03y>b*iUMx2"
    b"n5EGLBh7IT&`TFc+eD(P6^qh~LwJEG`FN>{7v?V|J(l5lP{kM0G(w;BXt6X$7G5cj5}lL3&Hq6V{Gt7WyZ_^FbD;9S%@bJ~ohcju"
    b"1t`!)mf~qT7$Y#rO{ralu4=x}>X+Wx<XG5Wk4Bh2(_YRD>2~5KarVL`L0|XCWn?E0E+q7nDo`L;4kd9Y@P~x`=KvxXQto6h!uWZJ"
    b"RZq<-DFw*KjU`83fmm4Pwku*zQJKk#U+^_OQFU5-CU=;c#`o1!6?1MCQooi`>EKheVPSaeO<J=l1&@4roci@NbyztR?Yhq^;yHDs"
    b"fXugL(10jcq%>b8iBjLV_`1ifr8o}a)a#rqu5jYj6OGrx_xR-R{>+(LaS568^^C$dB>gM<-fg<-b#erqJYWLUfLG_jpyWvRNgI=b"
    b"Z6pqmeTk1UC7g{;-l9N^3wOxvyy$0QG$o}1wj-ui?G>0A_4TmLAKu1{NyBHJ6NZx>C5O*Pg_L~E<eQ2xf+7gnBZG97IQ|$j0TEso"
    b"^Vubz4;c*rZ1m814F$sFmJYEWv@Y;(4lX?*G&nmR#?(YW&v`VogV%=|x-~Mr9|7^I_kvL9T}=!)n2^mhyqwJ5PAna8y(LKzDS?nF"
    b"bKtM4*CfStHV0|;V`blnw5&+hgQ;|~;65P}!U%^5a=@b|lwQJU#|uGgzBWSy03fbsa}Q00lZdI6-mK96VW~)Qn+J!mw2nmeaCZ}x"
    b"F_8r+wGp;;+vI7vGZa8<g$m!l48$5GNe1U=Bj;!nWg)Ynxr#}{7@jiM@J9#`{uGTH*yh|Wqa#2Jo>h4wrb~;0Y5L^P`@!U}a+EyH"
    b"44zZbhJO@Q4p0&;JPFPrMUxOyG^dWa^|lkKELwCGO?#s2eH9m|=;|Srj$utJdjar1qfZiGMJ%RR6J!N%P?6aTws55FWH8a}!%d<I"
    b"3?!e5t%QBEgHl?fkrN#2I2IMfe31C4g{uE6e89b)T1_EKqED*GCWM(I(HyG(4}Q_QCI|IF^rn^c=iPR%k@>70att5Nrg6ybn{;H6"
    b"ffZ8PYGSOk;nH|=4t|l@X5C93%EM@rrB^6|vM(0$!p0bDWO0){AkR^ZXge{Nbj_fIRC5>zgWN4Ljx{v3g<+9p-VC<PRF*?Rqu9bd"
    b"=Cj3;M$#Ul8ZYgtnwP-NO#yTD`Xh#zT3G}>JX_cp=Z16nG;K~ZiFgFSU0WX!Uzvj~+e;TK84Ne!4-iCS$sRyA`sc!Hy>)fgYBpO<"
    b"{Y<$ZNqRAaTBJCnBmXTacK(guz3@c;@o#JT9Q6$EAMs89sX^bBZa&q|@KyZ>X|9a3iQPIM+eYKezBwO18Lf%^>3s6lcz<Ra=aVsN"
    b"&<DSvI<WQBI=k+gzhPHrmEqO&WKgevxVhLIef$17H>kIt>lf;1&RQ4c*QI%GT|u=`xAp1$`!na$`*!_qeDY<`TsR}=<crx{d>XCb"
    b"ul1>ZGwmMbH}x;C>-oCz`S-6M>rk$A_SCMoPfq8j=bxvmCv#B$GMy{k{3s7Dex6;u-+XI-zwC^hk+E5Pd%BuWj!KJf<(v8DsPOu8"
    b"_u{gBH~RXNe?K2}&99r+-!EGD{ptPtvE8I{6D;@bqC+56MyvM8*f*N?<g(OSHO}tN&z{D^;rH(K``4qR#`tDB2QV*A0ovwZ*8K2v"
    b"cXii2x6XQ(jWefrdwhFW|7hP{Z2+XR`v1$`yEQ3`w2OlG->;}yH{HGcb_<FJ*2KEV<ctD>fZ~cB9f}GH9;!Tm{`z^IL@liDZ|yY^"
    b"GZ!<_72R)DO7fhKnF$uLD@=yF6>v*UMF+d{e1+D~BnP5;v2tlI;$sLPKM(j@AMN7IgAlS<gh5oKx}FJ3opkP$1QRJS9`ok=Vbo7l"
    b"N}Rn{lv~jWl%yN!vghdHRXo?wY>W2wBu+!Jjdf70Pm6T{pf+^9vq?ABWplLiT*>c@0}@)Gt0K1i$8TM^s2gFgr$HRwT6~xsBq`BG"
    b"3Uv#rjE7bY4Lu3F+vZcY4(>6W*bYt7txPO~i$7(Pv#hASZb{mR7u^jA&ay8D_fC5=VhQWLtJ$Z#m~C%~t2Mp#dE1-rcPp@?Su0tG"
    b"akqx%Ms40EL@Yd2m!keI-P!lNAl)?CStnuIB61J1ZPLiSFU>l+t-=vqOHXd@&D63imQBGLX3_1IbEak-SCW^?GP$i}={A_w(8!9t"
    b"CB29!mW9+>N)bU0Plr-;n%#w5*DdoLu1ykU{@5d73c9qtQq_c(Gi_|<nzx8OI&3uuA?S=+AahRRq@iP;idzj$q3-Pg3M|+=K!qap"
    b"=K9ycz2tXC>m-tFp4?&79!)`TX_+LlQMh&z7<aA}NaVIwWX;Zm0t7X0CE~Ino33k<V0EVpT8{#qh~K6|7i7KSTxp;>r^Eb47ux9L"
    b"UWy|pS}RR96W0#1)yC_XD(GbA4o%6;>}|ghlhGk=lm}Bc578!FI9gbc`Az;()RU>!(AeJoXk@D!fPh<_*|zsNz8qbZa2gXtpqq-2"
    b"xjqRL2?X|;7H!iyOpamM){@&wm%wkz;?zpNy5ZMxehgcqM#rVwg&o(q2|PtBL9Hikym1XxA02{{p#Ow%BZc37%rVzIhs*FLKy+|#"
    b"$8MSGry%l|&3Kd*t9ElYI*Q3~IXfJ{zaotr&Zm3Dk!ontj-?X`bdUr#xy@90=%`|1Zq=`dB)6$5YmO$m?sh-|=^U>3g9-B$xx5PD"
    b"9s^ZkYt4x=nt7$&77KAJL)a98CHq}N!v%9bY*{{EjD1|E4i^plt*jR-{B6vt->$z{LReiW#_gWVPMFhR8MnRd%(xv?lFCcl()=_E"
    b"Ju)7=q*9M*H38*8e5cn)GH#$7BLrjK-T63>n%=}0o5AQ1DRD7FR~4;dhFf+?T*7^65~!Q6LFii(B*|2YSS8-wtfA2r$J{ihO-ad?"
    b"i90bt%`i2f8Sb_o_i0u@9!c-!bKY11|4{BK1I17Uo^VouqzuC6ZYZw%#@K678tv-3Nr1tuSP-%s$z>s-i^<egf}3mY2~f6afrjHi"
    b"Hu?bu7@kNLnH7>sn_4po)}{BnPlj;m64?W?l)_R;xUCzsYGvsCM2gPmrV!}mVtw}RmMXe~rFXYO(KWZ70dRzonJ6T6*WtC?Q(c*O"
    b"y+*iCAiM^Lwj6`S7RF$jWHOk;oesjl`=Oh?qFRM_r#H(1C&yGpraA6~-KKd%%ys1$#KkxdQJ^Hyo5oG@fU8a7lC4P<G82eI3@d~5"
    b"E1QY}7AjGw73%q>aOoa52qN5>KccJ$_q4wx5qF0WVrld$pc#N5FxOiuEvosJxK@d5hovjs^EC*xHQ|ZYEcVS#s!Z~{Jqb2-GysYN"
    b"d!@#7kqHyEpIU0VJZZ&6bo=tHtwN4R!N^NKpG~G}0%}%@8Cf13)mtY%jl!i-j5vxeE`N?)Ff^zQRIlqe^_bQWs5e$9%jv~P&zqW0"
    b"Peg*L+wE$7v5NJST+kI)`gHL*O~h!A<%Ci0r@g~S^9uDiyIB$6=*s0OrgOLtviv0x=Wn$DyJdm5Ov-}dEg`$*{J6ztw>&_P*t||P"
    b"Z_MVUv4r!KCCuvs2|Ju8PkYIzj)oRPxW$P(jV|PP7C`pN&;sK$+9n7LbfPQk-N=~4;7_q+71Nw-A!K5GRxFiO#4oq8iuX+w87<VL"
    b"iD!cgH{Se)+SAn4d{qc&D{8dqwNI3Cr4oHIYDFTQm6lGM;ONtxJ&jrtZU&#rSR#^>&_ZgfxbYgqzId88Gk1QcjetZgUnhrFJqpMW"
    b"=5i;HK;}ABN>h@Mt#Xb@(vSCGw33LRfUAvikrK0%6?YXE*IiqJ`*y1U(mRwY!|J~55|hTFuX+t<*;yBI4NVD#`k+qg6!P&b*m~(g"
    b"h0`RXldx)&ojnnYo1d2J!YFz<A;`S~Wk)Psjxo+#Lw0SG;iqntcb*vbv~-DzQmE^uE8SDLCE}k`7dTb-TqX2+j(#q{j~cP06ibM4"
    b"j&2sty@WC0<D4uUwc{G1*XxD}w+_kJnw`Oq(tZW+t$+%qhX<8Mq_Y24RJIwF9T(M3PbXom1D8Gsw3`;T-f@+!+6+j-FLUCxb)_9o"
    b"2$|MvXc`R|cBAO4ggO&is5IGF3-E3Tqa#RF4eFJxrqW!uWkJ>Fi#|&hZnCh?t$d%{)_Q+7+Cyc$9bVUk%@klIV$prGG^mv`ppGj>"
    b"Q;4)OzlkZG%tSS{C^P}(w!4rHC%@co4Lyt+%mwWNR6pfHA(<Vw{A84fi#;JDKP@!5T*lNn2{PY}-)iXodQWDfmbmZxano9J$^72g"
    b"MWhLJ<M!U0X9Wmo(48vnbzASX%nZ0%mxg{$miCr!VF%!+!g|77(@>Rb^tGWmpzcR?-H?%?g;BrDY586Oki1||kgISU(}XwoWUV><"
    b"sCA>KmXmN(ove0F)*Rl}4MV+0T{(<mdQ1%26=Rw;r@Y=9ZB9_%g{!w(z&;P;@H3`_V_fkfBuKg#<)?%;DAyV}XIJL?G0B>XmfkTm"
    b"r9HY63gtz+-=e+IZkEWi?RL~Y0%-m-CeFE#d7+wLL$mG~S{yZJ+r*j93c8{oYv&xvX$dYWfXkAR)`6P3Oh!`=xGbS!86>QDYN7xM"
    b"uZ?cl7j?i~5_v<#-N?$8H~d{gGY8qyXq}AC8@c2Hh4dqyQcF)8(sFZe4YFkIZHti>x^B0SO?@35R`jfmNPm`7(i()xY`Hy*^rbsq"
    b"ZbU)nqJE=&uyx2|+j@)JfQlkm9%rcomZEH>>*AvDj_i6PR(FNaE`Tw&<VL<f2w(di6tZA8ZL;l2SvI#lDA~mn(y1`g)ne=ky-yvD"
    b"pU7YJ{w6DzQ{tLB;o?2jEQ^*0KW@jwF4kGI%}u+LiLY)fx{ez6nF!^Cuu=tL>vrL^A&yZ+@Ndogm%%=lzXq5Z1)^$DuGbCPOH|c3"
    b"jmPeRmzC1ZiRLWgG?L3akh20hiq7cPPo#TxFo<=B3P>^)tDNtMx^qsA#h95xGD^2es8KhVc}AcLrK2|KUV7tZtdp6k9+C)}Zn+7i"
    b"A9PTY5gMo5vopSc?)QMy#n9`iDml5-OG4%AB#pg@m!po&t7lW&2aa4WA~_Qle6!aYMEy}cLaV0bn?P;8kH{f&?wzwm?9=#e1L3F6"
    b"R3-M#23hkXA=J1mQ0Y;TQa8BVK69YD)oL8}gLARyH#<;kC;bg=wt&m^j%ZfBP9uc`A#h#XqCTk6)Idj5B8)UMvF5ZRfS<%VRe?Kk"
    b"uCQp4*x|P0Oj1HOw5v&{hQEW72O@byiYqsP`*i}S*3o%a51qZyzLO9@5o*jucUZQQn^)>zHsqpW%1s+l(WcFN6QV?0hAyL@MJ$1v"
    b"nHQ9zIZ>^P6z2Xg%cJ1lH7B9f+=QuLUm7~)vw-WvRC|4csnbIiDXq>-3GGwdE}@rn$B;F#sUVHJ9YK({?_{X)MP}S{!yrW@Y&=JE"
    b")WF}W#`IIk#(sQuM?$AxH-RqHRZv#=giLfA%w;!oWvc|)>KqG~a?1(9aMA1KuSLrbQX2|f<F4{CDHn}<o=4;s3BI_FMl=|i=NYd?"
    b"{kuvmQ+~6wU`K{dcq*ig+k;qEkV~mSUIul$JtquZ+1z^AY(USxvi$SqQ}b4Ka(0f;i+*a_F;>&NHSG{8s@O{1#p8LRc*co**1I)1"
    b"Mrx^dv{dYt!1fh-8eaQSQ?N_umQ5&zNS}I8jZ)XY_6N;w^*NibzCL%FJjuZS7(7Y!yf;guuA7ocv-oPxJY~Efp9i<Cx&|>$2K6>w"
    b"5GWXN1rmDHW^r#C>^k@rCl{*5uEXbkbFxW2Q#oXk<W;2C(Nxs9C8D}F?Nae@Jxx+=!6aELREdcK>wBK3P-qNOWjrKF5PYUG5A#fK"
    b"R9dP+3VsA`+Hsq7>*2UG?ZQ;*y2&IP83e0O$!yY`#z6_7GzN-VYDNm}CM}fIU#XtYtDk;D_FNaLQK%{eRmu8+Dh;xB!UX|g^Brmn"
    b"wrakwb<#PJb-(Y^y9-pVWN+h=sNb9t2<9rm?u&se$h|wo2C-r8MmdDhbnOxrkZwvFND@6aYr{NOHh8t?w<WNgIyZ+5VpND7fdo`y"
    b"1cpRhVh!AH6x%P-_c_VyK=9`v#TkK4-PJukdw{}k$t|r(v5Qj_4@f8!$#VOylzPQNGYb8!lcqYI2NQeNarC7iZ3)B_qx4HcK2=7&"
    b"JA~qDS`s;Ho-#_YyHg4%tD(Jx)V@_l3ON*7N}ODu1#{{JV76znC2OT#3-oy6+R3MS_ghi`jhyQa*h*4@D@mK7Yo3J9RLw*Xj89j@"
    b"+W8aHYgvv+??)spZOFm6k+c4%1^tm(xN^CT!9vG%G^0bFr9ph>jY!G_S4lKWhHBED8KF7~f?FwnN%o1PcBDd+9u%Zd_)MHAsBV{x"
    b"mX3g*hc0Py_pA*@4weV?LuhsEu<o7&BJ?^K0SK3fSuf)Qg;h8%n8ldLg6~kYup9mciwsD4b|8{>C+^roZtTyX6hhs|=6-7U^FiQk"
    b"6(~!jVEpDcpN^aovQ5rtY0Ir5M&t_p3U!H-L3Jt1U*sSRIWi1-Bm<)^(P+c1a*bWfzxc~I7-fwhtc)3gb*ZWY-|?4=px%2b!NhZf"
    b"k?LXh<q_u-rqF;mz+ECAlzY+-nLk*hD{j1?cR(G%b=!BCAL+i6ddwxWP9?w~k-V&z!o0fQ_{4M`0s&8$S>1t(t|zUzPR32SX2(#o"
    b"1~lUk4bCXY88Lgl#stax8j@xy$n_=bfMvQ(Dc6{}yjz+fj5q?#cAs8U@6M~&!(>aF3R(DhhFl~hqMk8Qp^o}2j6fNl%%ugj1IZ>n"
    b"6^SNC&_Z}NCz2)za@qhv2eiYMkJ1_%3oK|9gr?=1L6*xm54>0@riqM3?GDt7uXMnIRJqjJSx%&Ig!xIM<nZtxci|c*VRt9FUQ`Vx"
    b"L4TvrjMUJW1zFKgOYK98G&@9utvpGVesCpwb6`fjrB`&p1tkMZ=UgJ)$Z%lzS)UM9NdnhDf;}hwpbh<zo|3?~Jy729O*cz0=F!Qx"
    b"6gJmLvI&%pfdYcyy%Gh{P-(-NL#YO`b~P5mz|uG}^+pGj!n9-WO(n_Y%|i;V%v{{$uREo_G=y2Mp4txe)HY~bSPB~qR1!q&^InsV"
    b"PCiRrK7?I`zCM>mUy$&#jIez4)6!sy;i}iZ(l`g6vMUCk3Ii<-B>;WFWI)|<1@Z)0QfnM5)bko@GWr5ipxoHFhFRTDLapvMnEhmh"
    b"E`XZPT=C44^yF?+B&s$%RNQ67l#pb>Kprb@cB%WFJ-@oE|8Djic4sU*4jze`1aqIpL}j4JLh3c;>!Hf^{&MY(z6D0Fhx<d2F#q{^"
    b"Jwi97>pppx=}VAWWBp$W5<#LMjmDxXLq>1qNexY(G**X0F!lx}NwSKICp8wLG8%E<>Bku~=TL_13bIfPp}XfzXtl(-T;8C2JB$%E"
    b"j@4Ul1)YJUQmCoxCU6<wOX%~r*b(1WO{<vl<jbD&Q1UI8frO2pTt=$JPeVut94kNO7KJL5Vwtgo5KAr1u8dt(H-2MQ(n?2l-7xjj"
    b"E7vs%Sc-(><Umu!T}Z|W688l6(7dxZbEcjvFSk{aP_e9-5n6g<r3vK*N2FXOSdKtGF$1Vg;d%{C2tA?aDp;8)L=M#sq<GJBi4{!M"
    b"QN$_~$umvJ13^mS7N77FXtl7al+tAUsbD#R=F#vcvNvbtNkVM}=1rBiS^&LzoF<b%gub6;#e#UE9ob<Alf#-Qhe)+ytg`WnC=rkn"
    b"1_&~6>0F~RqNv88*9=gEEbP`pCxPy4#sP}zl0hasqDT>BNYq25sfdD&184;ih3isC%mt$OL=@FHp%HQsWW-}Bt{$Ni54or=B_uc_"
    b"3J-S-7l=aXpx|K41jht2R;aTGpZ<m1%20iZko$RxRj13GgMD6)X|67wT2%#~YB?6H)ahWI2HhH15G%h~fh!(yg}1-3n9;{j>{jKy"
    b"@rZ%)RTwq}a0Yh$bof(D>ow@Q@$JRZ%ex!WT0EG9xgJzHEE-U-%m!_WyyDT5yD2uG%GzJ~%PI7@iBF%F=#6{z?Ah=&$#bDy^_8(_"
    b"Ku4Vs8#j8Fi~XYxqn@%Xb#To#H4D&ztK4Nf5DBjM;xmF{Kkcu5(vREZ^AnQDX<2q4U&+C}UO*W!E^W(YZ(VMJ)v>2pu2>A(Wj~{t"
    b"ux{I}(Kan4(Uazo`#C7<TZcr9_hhLxNibd7lYF0W^L^iQ^zz#Gm%VtT#VgY*!n&nJ!nFliP$lzC``mXG1U<Std|D8bz9OzdM+=Bm"
    b"6ARindAn=)T}bTemE-tL5Zm5rROU?~^xTQ9v>_UZyJl9b>p~-2T%sQ4vzeo&A+LI$pW%E0;WL^Z7raFLL9Ryyl)z57my(H}a?9c8"
    b"ab>x!JoiwC)x2bUQS(fgs+&=(ZFtJ&CVkf3lLmoy+blH9etn2Zm`}Q<ou}@j8V#n9@}Nq`g-6yhEg+mWzgUs9Bo-!z?g8sFXgaWK"
    b"YkVDNC9AFZdQ6+)N5u0YTd@nJQDEcO*y4(mmYzRluOETGth46bY72yDv^iO{qQ0LBi}~q3h62RW#DsK<!)}<mV_JevFu8Q0S$WT%"
    b"gbE|whQ1$r%dOae4%y~ysB}ajCR*(H9XF7mE}jx<=&gwJMF{><yz)CyP_<GWZMegEK~M#p26CmnWltzbqq5CWkUbPZdRSs1yT;CV"
    b"-NEEgET{1KwCVuhbE~<keZI%f1N?l@TtW?=<7#@z361<cLeqly=_J-im<6R~e8`q26j8d+8Sa~hoYlni*2Bu>%Fj(Tj`k+Du|`G8"
    b"EW`3W8tG*rnVXKjWjb?FXHtC;vSovJqnb%GDsYNNG|cV102bEiaf*qtF2N=QKOga@s?VVpC^N(fhEoH=Cc$w}gcui*My~;tE>+dH"
    b"T0p+uk2cS{is!AG#X_{x8Bj|nUsu6w3?7zdXYDW~9$KP2;%1ftjc^C&%l(pW-2JiX`4YvNTkg@sX(nx9o!8KahN@Z!N^6eLXsH}B"
    b"P<JS7oeG5mf?y!;{TAy4kgI#uy}695{;g^hiGQ4FtU**-f?cl#j^Yyc)U+k^jNWt|o$k=@8xb01Gc~arJIUoNhUhR>TIHUCUtQav"
    b"i<F@8B1-w%E^wK3$wBQ+!~)6?Xf6+h{I=t980k52q4SM3<1j@_O5DsJyF*hULC6+bw*4z>l?-%Er>QU<`jxKAp{k0Di8<q-X%}KW"
    b"9xtR5@AG6ce2W4nsJjfc+Q=f#o)+yKBeTcn66G{m5oS6OMj<WeHeChM#$9iB{dGgafaHdyjd@0Ewv%kG(u*_6uLboMCNUsS)%`}n"
    b"N(OgVL-oE8Jq3!RgG-*vLu!3_$Z`oT4<+qhvPoCXWZQJuDIv?%qy)+kG=3<6p(2v6eY5el4&4gW2F3cT@$9G*0%~1%$ip}(+=7c;"
    b"F&Z@#xL~X$v#6^eHLv#|oS}J)1c4>;JqmO|B&=HNRj1srSpkdH<Y}OKjXaAQ16=x!#6)V(T84zlVc!~w=MqvG1SZ-rw;K|VZ2<&L"
    b"OPO@13T_oa#*Pa-o;6Z(JQPsprV;A~wN;2D+pnu%+~*rK&N1Y%w%9yKs8&fE_0NT{^khp(6Jth)D;*Mg<Q7g2ApPaY9j#`Us3^Ws"
    b"-~wh1P5b6tIwQh+E&G@jpOM>Y$)o7JrA9mmg87}st~AB1Rc^^CLZ}lN*h|LUd?k{D?zGdwAUnnKm-ltwjl|>3+{(~cDuVI0i<=fu"
    b"EE#^Xi5v2<@0ZoySgwk*6XVXf$!+=4OnPGXdmG$yrX^V3IEke*3eHUBh|hHV4f)HTl`+{_qq=Uu7~|*EK@fI!ovn=2&2H6H!D-GD"
    b"Zl#dfUQfDfrUPh;83_QAkp^YT*n4cT9-P>L&Vn7HsiE0Fj)_=>uM(XL3_OX_1_Qv(;Am+snWeMT(!9f7^%l0qyXFyNUb@P!?vVD+"
    b"Ts*=vgY@R!=^FeBlLWV#DA1ADSD?P)R#ZrSnk+t}3FP+E+$@91J!}Tjskz>hO|GB#MM!pe4vARp`lD&5Ft4sj1?obCF3J8UN$KH>"
    b"kyJzTMx9DqxFBLyXE}VD5sjff%m;|tI|tIM9N|c@9POHNtfvq)v{E<#O30?dTHox{9nO1;Y4c$jJa3hYc$M!-e>v?n)SWPiS=U7m"
    b"7by8+tGnpi#R@m=7y2f(bQQ{yw7(ielNpi<TwK}uGb352m-^y8mV(^+DohsXtO(c{rVYfjvbZ0w-B0Zaf*$VQAZ+^ec>n=1K}K30"
    b"W8n(|oromUK7E=@1tFQ$I|7_4L`*PzovXQNO;T4+Qzn3^r-IDOIx3a!Q}C<&Ga~<jl>Dt!pQzrKGdU*oLETK-)~K_zvFveBu>`AI"
    b"y0edBF<Z`rgRT@yy*>P7C%4kFRG~DK@lb%SWCPm!oNg8SSm)+jmP<_u;<0P1w2<&tQ&J{U+JFvPDD<u|AbG5K9jGq7VD6{x#JMfR"
    b"Z9pRFTQ|LLZe+Twp_wYvW2=+Odu2_}0v>E#0afc;88>r0sbcd`xwNdQSRB}DyLoc8n}I7&5%siuN4RLxzf_0F0wQRq<0^I`8)JT|"
    b"q48svfQ#YjhYf!(wnsDW7a6&E15*hwkEklR>OvvsQdY`kK;$JpAl%J;$dXt~bE-Ci`~tf0l592hpoSp*8GdO&-JnyK%!_?6QQC`^"
    b"%=Vb+R_q7T=nzm3YGcTbyd9{T%|R<A55f#lIeCuzn_a&f_Bh$~JyVA4dGCOOQg^&Wso;`DT{pL(WS$@^nyi+_RSVjgxSy$$@3736"
    b"PV!w0VKwz)n)Fw@Udx$@ZsF5DRL@W(kuOJw4qN8OF(rHq*R4s%O|gu5D{c!#_KNj2Dw{dop=(Zc;@Wzr(b;NFpv}Rr_y|F)_1@0%"
    b"I_?ZXgk?eGu)DrQ<yTHMcHb25OW{7H5h!?HJ=n|<#BvWH;*M*`d?RLNz;g&<+9u%b(8k`=Mj)}zZ|jSBjAhS@rKsFP-vcN(=-v*a"
    b"DFqbtiueD;8K@qkE^RcJAWnGH?Q;%gc&wA1V;&3Kz{1YDiK~U;e6l#spy)bY`fPr8GGQlI5^<XMF8L<mqg@Xylw8C&-OT4xL+G|q"
    b"tuR&XZJZeo`DAm6iP5<|KA+_9`Q%*4$5{j<t-9Oo7g9Zu`N{NRbXt#jA>KcI&a1E7!Y#=V+g!NCg<AxzO)hy(`i|P`K%=<oZxam#"
    b"wBks@@0B9nU+<PK6cE7=qyZ89KPqsKS2O)ukC*J6#{xq!9mYCMuwjYa(RsUMU3wq7@F+IjU}k9Yms^g%>YoqXU||p|*pPe~YjV%g"
    b";!#ZCcNzq5yZ5U`G3-Fy4NW2~+y+OBXmni3p1bZ#P@kWy#v;jM&x5278M(oaOnr2WBe!Ei`Khsj&N<81lhc?%2nxNK9i~Oqtk%1Y"
    b"o_yUAbE*Xsf4PoFy&k#lj8Gjy5q%moriUC%#qYWB`6x>#W|A-YMik&Vc<9#GLQ;_u5^l=TRU?@;BL3hwLn@N`T3sPeO3s^T^n2yQ"
    b">Gh;*)-+YdjRc)P2Dc_8q7J8n2|>`B=&kZ`0&wP1X?&18cJe~ddk5_5p#(ar^{Oc<u5D_Ba7k~=Umy?&N(ZGOMcJxt7B0a!*o9~="
    b"w6=V6XDbi~uL5nBAceI^_iWLo?=;+NvyEryGTJo8Uc=O*hF{+pAX+nNHoD!kW$L@A-zauXV7x1PH<yl1l6rq0Zi2)!0l{`|_?Sbl"
    b"-G3ZlGe$AvKCc!83UX-_a%XWZlxF?7{ZpoEag$$f){YWTr{0hV7Gz7F?Z?ILLBG_OGlJ=%S5Q}NsQG*ns@~C2%h-bMW4iAZq)-!Z"
    b"nm&1}0WS@A)QmohWN7G%2IE2yBE5fUl5Han@hqH4^zF7-7ridI_R?K550=~RW!+jpOD(b!vveyb5lI9~#S^kIwB+=<XuhpEShxuV"
    b"^|`!NlSN~OZ`Cj@Ehf%AJ<SL^w`<~wioU<RMpO|37+X?Cr28_)GjSGFvZFSb&ppI5Z_W9Q3>_U>h<cI{n=v*rAuAUPXDc_S4WWIP"
    b"n;O0_2h8En;F8-)CG04Du{8z?=w?w?$M7V!%n?E6wy6cK4P4;UE`1<Hv)<OY{jpDZB1Od(%0)-Vu48b;!?FP-hP4M{+Zq=IxN;$f"
    b"t?<1evdJkV;#}1-tlY)rcC*<}`Vk}5eB3VxoBBDCretjhp35Z)+o1xg<v!7H1yak3F`+4L<jj3?BqVCdcbY;?c<uV6AT(<9WI9~l"
    b";eKD;L}2{3%-t<*nE)xEt9n?*bG#<DSCVXI3WXYQ0&4u^TuClLjY7xJn(XnQ7Bl9ovDES0uHNkW9U&%Q2J0p}$p>7~rl=H)g0}2W"
    b"F-hJEfMg*8RT4Rl?i3HHe-f0n3<BG_c$D#MLE>3xcp8~=DT3-IH-{o=6pu!JU(eWevneRWJb?r?uOH@23|~xQCAmd92u$}1W^w(f"
    b"pJ){*V{6(9P)*k27X%oEuyNLaZg7WOL3w%s-FCikev1~~c2A-ec9?Y&U<a4&?dB^ofUA)19Fix;?Pd@SKmdelj#4HE6exk9s4?Sh"
    b"Ui`d>X@<vA$4s|=CyBtgC#}W|*CwDO`V8v2$#Ah{XSwHO(@qIm6i~_h21<NoY-CLsYmP-r5Rm8+MTitI*14DtWK&ScsTc>YY-xD{"
    b"0v4A9Gy_(R4bHk=18%IvC(4pGfa=SU$u?_7&@wv;1sCfSae@MnQ0<K!3fPSVw-V@$U3V8vdEM#YIKB4OCIqPIr15_0#USc-J`7HF"
    b"8~ns{LKBalM$_p@nB>H8a>`DY2ZZU)wD8?O&`Lx2EPM~!GKGNJ?IxexT-2@RK_v@qIynn&J$nLZr8Ht+EMg@pD>LYi`phMhTSy6Y"
    b"RPgNW&_eIumc(H@wz7EuW}#jrGw3qd$=HaQNgs682WK$dxBYGi@^~~}CB)bc9R|v)yq#{nB+!!E5~IP6xC-imEw48lql0)Y5Eab#"
    b"OTyM7$eoTnhN>4?`vi=;zJj7Q8-xqc?oUrD9;h`H^2zY>Kn;FVxbhxfxJ7QW2WpL>COCg($8?1cO(}34xO`u8@Sr^CFj)`V09pZo"
    b"LEgaaB#>3B;kKI`s@;f+M3X4^#f@&kfekPl9Z(+%d|<%EGor(G^XQC8qWN56(1?HAQ<b(5vlPh}5))$Dm_h}s9nhEo6=X@|;sh3p"
    b"t5uEUHlQT3cDU0)k0F4LCGaba-l}k#HP@SF$C+Zq!xwMoc_Y5JGc?Dgn}IJjhK;NPE;k#osT2f+k2unlSr8g41QKXih?PU6-VVSl"
    b"lxD0ej%Cqigl3cg*Jwsz>MHe^7DgfNLaxQs3MpI)T^vhmab->Dn%$}hg#l^G+PjeY^kmHe)q4=oi)v`0F%^PRApcC3<aCFc0PLxT"
    b"=8R8Yf?wm_>HDn^{>%|ii*&n50w-$*I&dvfw+nuSWyhwhxS|jP12=09rj>3KMp`Bs(%Ul%mPE@(swxFtK91Tc1o>CYf_@dL#H^S#"
    b"Cm49f)Z6%?hgp+ASBS<7sqX~$i(eTSx1MugvBsO<Sa_Bij8%Yyo4|aGNh*uXiVsPbX2qP)7Di$`_e=Ds+_V6c#%IKzB@x9yBSuz^"
    b"FM2ck7!yO6Y^+QG)b(I<R!9e5MCRBUU9r?wPtag-xSQf;uLLb%QlRTEFpC7aOb8qIAu=;Fq0L)Xgv?Cd_aC-{;mcwMv`HQogMkNo"
    b"CJ`;HP)aBxJSfkr+z-X?Y6`|XMqQ$xFlRVE0@E2?x_o=K$7vSrPD?gV7^A>1d<g0RGv0MpU?g^MG1C{_80t4c?J!W%-L?ri31bdp"
    b"qDolSJhS;#0%y<o)X=b8KK@gnVKL6g70I~C6l8tj9)U*Sh{_$Tjq9>}1Eeh|aWU`={3JCX(5xtNMv`zX>bsD%;}NUyrbrdm#K<rj"
    b"FPWh6ZhoM)SfqaFazNu7lLEQTDa>C{Nca@OHB?C8Lsq?1$FhQ6ToAyb<!ZLWCr~4k2#lL35QsDpAB_|q;c(%Au@ZKDQQ$lK(88)D"
    b"!OR4cMp9WElJfQpwzW%KeLEr3E*fWf9JOYgyiJltSLsamsCF?>@bnkPFx_Q`H_UBH@M*EBOAc?S0@O_#Y6Uz;UpMI69SYUD-3LIq"
    b"b$JH;1ZC}FxCBy?DTkyK5XnVMeOFdHP<&pi1hYslaori-o`wk)O+ZB}zmQloV6tA>5nY>LaSf5BuAiiAtb_3Iex@ssitE+{>{<1g"
    b"rV@GUCX+7cM#nF;Ofz}w*>WGV;AUZ|XNV3Iz(&HnO~^>EVpvQpVX}8wIWI8*F^f&BCPae5)+nU=`^gFo9MC7FMTGL8HFxYaq_T&v"
    b"3G7GM38-wn)B{wdKOqi8?yGR8%NcnzDLNRJTo$-g8&9hyM%r#0>qfneDii$y8Xsu{P>Wq<yw$UBr(&IB83Hvn$R1HcI5kE<T63G&"
    b">xLyvrxjO>3n&Q}t!9bO*1d6q&q;y6a?IVRn-Um~I@>AsCna`WAP^|m_2$-5d9Fgubn_4x6KEl5OrQ_08CL_RzAn&d3ao(>N*6(C"
    b"xUY~~@k1aEa)AwD19jEJljQ5uc3@z1n0sIbNrAe9I!+N>6fjhq1Kd-^!ya#Snq(z?eDXELTkm-5MR120X(2|%3GQb@AZjn6V!>td"
    b"Vr(7y=qJZVKZK7@5Yh%oRNk-I9IkTE;>~YZ-Bo$>J!xV^1ICOyS!k>pq8?Jhw%XGzg%4Ta89U7Q4MmX&w8TWPAZi-;$g#qtU^sgZ"
    b">bm-7rx4IcfL?*3fXMa})NBaSzLNc4{{)<yxSTrnBsv`jrDZ6lN)&P8h2}KK@*q?~2jAja7n%|Zu_oS@azC+rem0cIZ4?M3(9Jw<"
    b"TZuKM*LXv248C(BnZo-ampis3l=yZ>d>b}_n493+CZU~d;>#YSJ$LU%b@%jn+jn_7_PLqqtG4EbZfS3-7pB&(N#j6BfKBB*5xoTu"
    b"o=#UL{Fcz%*oztI50+tE-%um2LF@wN%Q3!wl8x0wAuferrH~o?K{P0qU1H&Qh-0b1@#(L|7LMfz?@!*Ah9IA47QS0_3zv%bu|#m}"
    b"{TQ?BYWW(^e_VHQJW8{=ZlH#p0r6iNFf%CkF!eMm9%GX3-o`(#kJvbVzfRnlTaDlHO$wK&tHY&v%2A@bOSpB1;{?afOeL<o@$gY%"
    b"1wrAMuD~Hl3=T;!qPfshz<gVUOe#Y<cBvG+_csAvQmKcsoxr7wYEaO^7^ZG;>XnT>7)x9LT+1p5#7bc-TR7(MIw^hBT~Iu(KgM-5"
    b"a7kA)$n_L1$y^9jQWYD-P6*@A5KwiY)B#c^fZ7USzOMpTk{JQ0=^jC2prZ#6uw0}t77Y~W<}FFPavv`dBS9+g{UXYS;Jb5id@}%a"
    b"wub8pj_C%*B*yC|jwLoOaO~h1f(Fbta6EzW+v*@rr2<~s;8YXG(gDXO91j_&<LEPM%>CXG3<&z^&TMqf8jjyHM;X`9{oZ-B;Tm_p"
    b"dmin$#>^M!C`;lR8jV6|wn==WWi&mftBa38NvU48`@`vy?=k)BFjT#hS1M-cN94!bWk|6@x1Ve2fxUED{=RQe{W4@ypsEda$?~HD"
    b"-;`lLU!#oWluoA21YfEf(OW`B#Ej&3G%lm=@zQ1kPf=}?VkH~g^QF0TO-M}Rh`qx;(LV9LzGHl)F5^jga0X<^S*wn|jt1XU4`E&H"
    b"7z%qeaD=aJCM{ARU+j&|Pbn$3uiWbB2^lgjK3N2esP7Vo$c$q~`g;^W7>1i9cSrUFYwH%z7f+Lli%Kbp(j!D5ru)u?K_$pK)~(J3"
    b"`UH|*FQB>y%DC{E{jcA-z;|gUskIGS?_B7Ni;&HUs969PG?U*HV7$HaLs1N%f)?Le-@4>V$kJQR5hZZZL0ycJcP<#=vT}1|3KB@3"
    b"Zx2@uq8Un=;QP3Ry3pnaNX*pu=HmHkZbfmxqJRs05qf2i#7an%_!+)CT~5#<d<gpATvYa~00iFh%{m&?g|9q70~Z_WeByM6s5X%@"
    b"0Q}-Ys>Gg3l57b!(*?EMgqbI9dKn774H^~bpUA)^`P+kpZ(Jmb;kwq{s0>;urOGdG>n`y>@detzg#}Ro0Kanq0bP=mo9)kpC+R=k"
    b"bB$csA>QN=Wsh8F?mHKlPu(pDQ2*AVDgp~IQ)w|(K>>j$`AG9g`kO&BE|?M7GP<SJdRi2;{Rc87(+N7Q9@9|)Q9*j?LLx<_F?<7s"
    b"jizvq9;O7Ir@e(v@QV}P1mzyE4(9OEMHN^GdM(pM{ktl_0EyaHBf`oU;v0|+N#mt}>YF&MA3}S?DDL&DcQSWLm@GJ4JF^rD725_t"
    b"OAjuLiUBrmTU#pN*9A=PF}8_JYZH1=aL(IXGNAYe2}dZH>Lum!w_ikDg`TeMJ3|0kQzPw$m!ZS<S(-}F1QdqX`c?p#K@H6c1@a2x"
    b"5Rj)u$lf&W6!?a(Cd7vyT(EyQaLePj6c@~;=V|5AvTHDxt{<*RAa_?5rBqyCq*XeVFp|d?hCtIy)K3-na)3~BjEJ7lB~6~Xh+gRi"
    b"?}^EuBQ)^Jkzqn6hv|f=j>EUOuK=+2w5Z3otl&Q_v?v5MWmW}KE`)*^B@ZqNtU;d&ctgYD&qEikz#{Ga5fvJQDnu<*{vb0hz90r9"
    b"r167`mo8Q^)a}WWv3K{}lPS}MoZ!3lH$dQ%3!}ybZ{KI%x}Z}RW>Roz#zpL!*g}y}@lt^LLufyB!Qva!1x8weJ!nZj4H6bKVO<y_"
    b"HU8FxAGhLfTktqyg8L<Y1VHNC=!)bK;7LJ{4_$m)6#I%1drKa=0Kj}Ap)Qc<B_w>%41DN5o#DG4k>mQStf1Xq+x{cz6-4C-be6pW"
    b"d|tkgbAh-IPcCHg_|62>1%%gF?LPw(d<KF91;nT?N08dkZN2rL$&(99dc*+yz7q=~^h%Cf&UeKGoyn3QN;7d1LOD=R^cP%IsSb11"
    b"&j<~{wtyx_#WiFiAD|1RCN4P^Pwyr#E-c?bYh+|RT0}x2Veb&7bWj?E>>z=&@cNF%Am3atzd%an?jvl~{6b6Ir(ZlQ$}npQyTHgW"
    b"y$8i3Ti0u79d*HDl%Y8_T@2wT{QiSV7um}%EFa84%hzBI3`#=c7<I8jfoXw~W89Vs75f{efS*-o@z6zrD&?)}`=$uJCkpt5D*=?5"
    b"I}QlkHv|DyToi+vE|80-C1N3<JH&&!FEQTGR9pb}r*Dfo)O5j;1XQ9GJ$Qf#brG|I!B8xsT+q*6;q|2eS}!>gthG?bPH-ZUEQ-?N"
    b"NF=FWS(v1}uFJv=ek+Z1RDx%v4ns;0*tD#$pE1TdbP_I(_c$K>=x-zrFBN#ny1`UA!f^-3kR%hrxtKulD?B9j@9P^VAOzw%JPTh6"
    b"`}g@ZKhT@gvV40|i7g%&($n@Ipp_?RY!%)?2eDUyrawVLTrDbi3j6m@euJwqg04!*pFrbMFQwZ;0QnJ&u`kf<3u_d4Bqs)b@dSy!"
    b"NyRUnfLf-$x8{%(fl~4VH1sSF(DF~v)Y`ZeXyYen<p~c-t#5igK=&DF-#utb#nQJxt}`uc4O?Lmwbgah5-&^Lye_mdkGJO9QpI$+"
    b"E7yxjcqUSMSx(9mRGeh6o1N;5_brthB-B~l=xILbd=V+k42_?#FCd!+7jrD!mSf6e-2&s>WYK}r<<z?x=u}d8$Il<vlZBRFW>f2D"
    b"k~Sx9GOKFn9KaRxX__x|oJN&JtCLsJY?jU^Wj>S00p=eoQoMXt)JSph6qTLNAX5=F^n=W+mxCcx8Y3+{$GX=UC4kC5BqmZ*Ni&ac"
    b"h@Q(I^(6c)<ioAW&$+Z~NFhJm1Q%-`8mr_vp9+AQecfFBkj3i<H-T+s$jwgC)IJzmc#C)94Y=}`6MH+GLZzm3t_I98G&_xVAO$Vt"
    b"h7imb`&kOY$_$;t=ju7W3B+xw^@FxiD?BZ<Fng~0c>sDbQMoG6@Q?MiBC)po*bN~aKbQGX2RGp|WL(fN*1UA71xW<ppD=&=jgnuM"
    b"I~7d8P399mowWkI^_xm9&7+BzLpmViNv9P}%HvF;hna39E^o^9`)8WUMPn)lnf22>y<M5ctt46Q!rOcjC9|D+TvUEC3iwCks#YkY"
    b"sdrrL;tHJ0%x1Hidd$-5x&!^z+o-sBGK@l?8dNX^FbrseWZ6=WOQ{k}$VixV!07jeR_PC1@-&;M_t}`<KzCd;H9^>PJezvA)g-^X"
    b"of!q6sN_n*DMf1Y(T$X&FgqEtA^Mf<wfWRM1KQhc{G4CulPKjC1d1G9h8uw}W7qA|qV3fe?+uMj%V(&IDZR#fw`s_VI2kjwJ8yo2"
    b"W>T%_B5E1@YKQ2F!XM)n52)?KP(sdt8<*A>?@{)KM0d-Zki1-NqA;_VPeG+q^R{Rk3HS(5Pwhp^%fWC_NcmDeR7J-w+{L@_J_i&i"
    b"4F@FvK2<~W=3Yv24L9_@nsm0HpNsQwxuGBOh7_FbDYHOh$VW-EQ@8UraKEz;IBzV86GKzCpySreKd^CKXu5Y@YU&B6f<UgbU4Fu8"
    b"%mVYcOTIllg&dUl6ZHl<yTkv5wGB`=pqKCrA(Mkx2w^tpVkAfI>XruT9{N#bj8ib`N$0+tg0;0xZZ>hhQIF{f!feJktb}%F!Dbxt"
    b"?7O!l>i9S6PlAq2kObd7zb!vN7d$2jc>XPZL{{SWo3!YUfF?>HVUHzxT<n22bXT|xf_)nY?Qk=kAXfn{_TQJffq|>8n`pyh0?0uK"
    b"N!<1xG0Zr#fIcR7FisA=zYfZlzCnH8AN=Y5y5EdR>m8JRUFhL?u_5L2^XILQ(oV|>fB7bfJW*{It&(3%gv7c%NO;dTKR|Q;8g%e4"
    b"LED>e&|^tR;ub_{$gXu0*s0viWyX9lbnC*#V+wwtZkh4c4E!<PL=*c9qjc0tUZCMKZa$r{G#G9GRXcxA1ZBQRs!MfWsHl!EFJE|)"
    b"qM2~Liq_Tj`q)k(lAKuF)9Im(2D};9Trk4gXlYOrLpUAHb`kORkT<GG?L&fqkP3bxvxSJe1&Q2kW9kbpOJ<3bUsi4BY4I4>UtfWF"
    b"UlDh+4LQvARx%osj=eh@t4$Rdtv!BUUAhDR5)J6IF*y$&Wk<MGh#N*XqL?QXB&(ixB|odK>u<UVnb3%0ccO{#j8PecLr8Bxsiu(0"
    b"1hb*o#uj?6<qusdXRmD@v5=|+>_Ig|-7w?G81y!u9_vS~z|AU`gM0!y*hZ5oKUGr?7ehKF?3#q%v}W^QZP$g1FQ*U-;NrT}tFb=~"
    b"PjEj77GPlNYYA`J6OD84-I%3J#0$ulUuxBtZ2Bz(ohncbB?HyeT@>VNoXb&W-)!0C1};^?EQ7!VQF{XQo9uSMf9j>W8ycwgE(8e|"
    b"|F-<>R`r(Edd<)N=5_rs_CT<ZERLX|(%v3AReoCL5KeDzujjK8TRz+gE`;pal6A6ZQ{ardphZ2Gzzq-*2<40k`?VG-f${4gpfP@9"
    b"r@`Al?tkyr9EiqerV}MS&Y<*odU55t)CHrzFSQgaOZJ9)jA3Yj1Mrz>ll{w6{f{J$aqxzlwLZp4-xiDqx4`1_`h5iz?E-vshE?qY"
    b"hpoSGR7zy`n*szo?rmu!xwDq|8&qvg^g(Vrd0ywfNeP7)D%{hr*ngk`i&yx1Ae(79&#V$sUc6J1$|)cWNP^%8SRAK@2aYi0sa*LY"
    b"DTdq79_t4%F<S}Mh%HB1W1;<+uj2f{k1ky{E_T3!tAju$s_+0+TFUdYFoVzT7WW+I7qHri$0<p*aOM`4LRf(lW=m?w@$IoF`t~kM"
    b"3`>d^gd4VKSv<;0HTVW20GO5qZXNI>sTQb>wv|vBu0vv?c?4NuIjI&@T*wwP$R<OMub<?@Cdto2AAAu@#UrRb7zbE2J;v%xW@{p<"
    b"nMY7rfga0>l*jl^DhH7>zAj`#$?MOlqClQP8#At`iGs8IStWlZe9524`MXY-S)7s>Ymp7t0COmoQ}<<Yb)URFBDcgf*z_u0nu}cy"
    b"ex;ram>%mPlZZPFIjjMpn%%xd{AXvVs1pbwvmv*<|H#bj)*D80Bbkgvot5)dFiRk^-widpdQ}B$xp>qeD-sL=vx&%1_`Iz^_V7Kd"
    b"J)kvMPAzB=@_Q@^Kf8@UOIg`J*F<jK3LmmAEiA^cdR??;5aojeI>mm_Qd^L@p~e$;SWFwxV2(gfaVx~)Azxy|*)8w*9is1O`eRIo"
    b"Q1eyO+zWo~=mV9y(pk-(AQ;F134&!?5X!6##lW+LU|+CWea$KK!|ml|IJN5sIGzccan)X?v4oAvj2l9pnzd36y!pD=^`S--GnT_t"
    b"C^N@A^%M{eG(C$)H-d`*hU!HXsbTR`H*k5;j+0QGxrUOuzEa#)<e7P`1Uql2HBQJ$kS(Q0_rWi;A_;SQ=4VzC?eijfl&PK;?jp=<"
    b"5;fkQR_9Id4YS(fgnB|#Geip!;XW^@1j5W_QzOA54Z4oX1)=wa*7*jd420I@VW|lh$cd0{JFM(vW~ADuw{8RLHxr`qlAAwDmjzHh"
    b"*Yi!h!_FIOLTJ5$Rsj_f55}BcSr5g=z$KttK$c*F2hacy8`J$__ZB)Ad-nx;spmyiijY2(^)d(y{Deyw$d_3_4%5jMH#k9$XmQ&|"
    b"&MSs@7av+-?i#)C4PlI$kNa%lzcOCyu@6D6Y&HHHRL9=Z<M3WB%Rc7@ntF%Y;}GwIZ!>x1ulnAQM9=8i-}&Zk%>5YiKgO-UxV~d4"
    b"7=q5b-@G;`4WtYM2?ljFc~D0UW+qA=Jj~=VPL*H-AT^aa1H?mnJf@Q%H<H<|OlR*xgTQi$Cgl~nbykNPO6htDrJz=5$>Jp7J-PY}"
    b"ENs#N^@>mw+nvSEO2WN&fUH^FheaBg16bP@NSpku&u>tAVCUURVVVmiJ&(SVU^hMt>?_n5;G)SnP)f^CAtJQhGvt&MepkjF02wN^"
    b"e2GfvlwMAC7b-A>QFqTgt~S9i;(~EUtPT%vM6Rr6KKX7^V&qaQuS;B~(5sRk%Zo=~qB9-Z0*q-BTqYrPG|w0nf{)B5{lr(P_9&iP"
    b"P}||^h!rRinS^u`=mtZJ84|K)N>t;DpFwEdVay{+e4UIb^ue?H?1u>`FjcEfecbwrSJkci2q=8)&9nKh>$Mo?eaAQ%OrzdD$C5~W"
    b"nDRnXH71sOqZ31e1fW0qB0Nh3^PrW+1i(Q6s<I?>kWh5vBEXwekn1`c^w`@gi2Idp*b)>}tF@${R@Q~p>JZPyu`d>{1n##(4l^vP"
    b"dL`kN6y7UZAD8i}uKXwH%Cag_gg4NjA217yW!Tu{+-m$Hl`e4^>h|{h2&=DKoqLVyR|c%8`vx6q;T-}z1bq*LW<GQU`9BoL9%uS*"
    b"<F+mRY2}e!ngyEaGCklp|I?V=`kK!(&_<ZNjs5!ddcJwTwFbIG7i4K|R_y_?GY71YE!Z|M+iPWoFdH+8u{y#JLMQyW1w}_=nC51x"
    b"Jg#C^h&JOX;`Ff`XnDabc$9#q$EED=anRBHYCcpv-kROdm9OgoXV=%b{j4;h>RkJQsCX>bLvI&!EC8cUd2bddY~jpzIo0u%-0?!u"
    b"^mF&?3F>)2%nycD62P$?24#J-bIS1}uL9+c71j5~C$uob4Q&-~3siIDWw{054WIXh9$VLBCShz6DA5q~;AZ2Qx#}cFpW@CW!h8FM"
    b"D5cuE8;(aX)ni{6X5yAy#tP#Mzbc(=Mr_6e&riWm*EAm23CZy|9^NlWLp(}ZrCva#oa@hb=clB0jHMKwr^c!iuLXY5dxi^XpNT>V"
    b"v;lBE!6PuwodbjX>z_Yw-TuGw^Zy7M%2h|bDy|N-<3`W(Ab&>lb~tdZ7xc01ne3~xZ+Mg}CNAaH_&EyJ(Uz5f0}|5$Pr&vchYSgC"
    b"a`Xo`3a--P<Er1F!v|=5Wdnegk{4)uzI+^YBKRdSWLN{;sX#yB6#(yz8wNUh2Q9nbpm*<}oo~>s<2z{ao7Bbr{RHecXkx70C+OQd"
    b"Xj+O-(CyhfXiMjwpjYptzAe;zgKoToR#ODc^xHoQc+eTxINo$H<~ajxuya&<X57Rly0OBurwkq%fzw^RpGzE&QJ=&qfHJ%n=$<Js"
    b"s+)z%K<D3}KM^#>P>F#C-Mv6>Ru$J3ygHge`2yWJzJtDggU%52fyjjJ5wvW4gC4Ay6rQBo-=x-`xOh-KDkuXje1jGq0$EoAkqZPZ"
    b";`I><RPN)r$>!4r({1t?Qyj~}58bG`fXB0uiU_9;USk^LIKr{!!L9U!<0X#u62_8(;|-2Y1T94`R0G<0-@RwIo^a|ALCFNicO2UY"
    b"s-jxfAskY#$w+}1XX04KF?De~#j%z)nG3@>h4I^yv9!t5SRkrC9_MZ{D)9*m91qyIz;S_N8^?0=FRwd@3d&*f<~K5K_OnYeqe92A"
    b"1a{=g2OLuzqg}bAkGJ}-`4y-sj<qpCf#P_HV;$#9_1=?xRTf?{CA<_T?2I*x@k9?q0~`wsG(%kz;0BXIh9@s<LwV|w;Ml{lD!rfQ"
    b"r7>QL@RD|;=wdidaZF02+Cr|FT1|<ffbseXuUj~lt>o$AWL)`;dmt+sy`gcW*8ynN>{o#UQ0Hj8#`A!)++fCyt~?wEOkkC<V}@Q="
    b"E@_Z~fq`iwJ>k{S%$}f0hM)(A@c>QFc||4YYK-Seg>TT(12kBi89+k*1}!odXNf<m*8=Ql{0sE`0b0T*)|fz_ptW0AfwoA~IDwj_"
    b"7wASuc#}fH;Qi=5B>^86Txr4smE<C5TGav@)YamNYQR9V!H`66XW`Ee&>&#WE0n)Z(z5Xlnl#_a4*T{3-B+wP(EXPb<nI0@V8%5`"
    b"3gu5|MwjJN)>D)<mE<R?=8St2h;CTV{L+8qmxwqA%vYzRc$o#WxF6Y*ftGJC(6{3|=)ib!AwMimBJvn@m%TubcJHL>8~HuoFc7y#"
    b"nV=U^AG6~21zOG@0+ER(Sr{H)pdIH?b^tSI%!7^mgeL&0KZGVfKwrK=+xw@*83<Zd7-*Jd2M^GF(x+f?_V@+*{wO<iC=>MenAZ6Q"
    b"?Y`6~qZ;MnMYXNH3k1*EJp{~ko&qKu3Rp4RC%pQrm|g<Wk!nbQ<WW;w?75NeANd>f#jHS6ND5oH-+h6WIuCg8&)9yCX>R%`=E?AL"
    b"`E)@MWv$gfKdDaS1G;ql4Z8o5f`U?z$P->2&9L<V9S{ydo8O?X4~qk5=p*R;H|XXAv`PkOanj*MswF+(y+wg5f*y`vpo`f%=;B+}"
    b"(n}yi3`DZ^4cb{g!{-j+*|)!X8m4@ykt(Rh-Z$vRx5Y8g+za%m@zX5SmoCjJ#{I}Qm4yVa=XM@02&st$jwE%Te$svE&NqNG`5Sca"
    b"r8`P0vk3m8hTcB{$C?<$f|<oLRXLmGvkv=8PiPkE(@(lpp*y${>7o^A7Qr(Reg3(I9*_Yx6<{GR(3gh`9>^yay5{&r_3cS@K?<b$"
    b"@REXTy(~_}{3M;;UN84l<M<_zDGFqGdx0*$!zW99_ixbJH)!V4m4MmzWN*y(r^u3=9g>9nG5V&u_p~@y3Xp1IL{EWaF98n=jLcU0"
    b"%ty}cWpNwhJ*Lr{_LO!1(XTWgF>de;`d)#Sn-9=jnmhzN8ozXRMFA_)3ts(oNwas*{x|5>J7^kxgI>LZ*2XW;jYp)%aQt>`7)!Vp"
    b"Xp@1a_l(#W-6i82wDvL!O0k&Qd`sa0nieF+=Nvzci2f-_%e#jfH7F}=b|N-;sF7^UxA18((2wUzvbTiYW}q$BNo>f!ss)M{=#lgu"
    b"nF*fLtw0+;Kx^zUE(3jdf`0s*(jT<|f_8p@R-_l`7JF{-`zQPc?Y@Kl^AY0rSIxdo6aSY-i0N+qBxOobK$#*ZL+G~zF)8fJs9T7f"
    b"+?Cm(_6OJhja3efRXCgQ33`L5OeR1M`=2rPKMw1M4mj@Pm|zn^1gyEoKl+<m)3L_N9}nt2Dt{F#|Ir4`!>Gz}v_gp}bzzMj2SNWo"
    b"zBKeVn!nNfjplDOf1~*u&EIJLM)NnCztQ}S=5I8Aqxl=n|KHF&Pxb%fw|`jT;E#|O|L~O2kVJpbp(72(AOG<<>i;WO@*Mp9^W&Fz"
    b"zF%&Z^YiKt82`T5?0<m|#s0dr>a}}4p|uja{WiZ|ipxc()e*XUYcBSMg&@wwRevD}y?Dj<+r4hwZVQXfqSpg3onM|0766`Zg=cqI"
    b"uKqaB7y0UsMSh60C#s&%?{_=%PG1ySy?L+O;+8Srp2z%p)e?mEvb7M~eZJcjmRvkv3vKu>?)FymcE8haFXCk#RsVr%wZHrUEY06B"
    b"t+{yF6UAPS7dVbzc3VO`U#{Ezxgf?Zak1<JDXql<u=ZNK&=z8@GjFZqMcixm`z@}In11`mKmM^?tv~X^eEG*t%>KB7jF0oL^Jbp^"
    b"`n5V9PMh=L>-NXj;c))#-x*>5_HX|teXT&iAM=movO1kV)?bI+$2nbn{Eu_`wOaj;k8FP^_8+Dp{m<p<Yja&KKN#Vse}3#&*VWg@"
    b"ef4$tpU3&~_kS>mKHU1X+RZon%|7|qt#*L%V{`i0&A&3Z_p%3cOO*7-;`ZTfPVtpqPQN3`t7Vhn`sWA0-7{e4^l(X1M$Y1PUd_M0"
    b"=C_Z<JkAjI37A=Zr1Min0w6?2H+R4i&yVwXbH4rlG1f_|(`CRm`|~RKf=@pV`~3EC{5o7$r;qsX^|d-35Bue6AFn>nhmXVM>*LD("
    b"&Wj&$x{9;o0d53l4`-x<L7HFSul;!wGhk~*-)4V0&+{CR)6IE(*_S}s*Rq%ciR;bR4*&T5DRTCk3Hmrcr}<{_vDqCDU+0ez3_pOO"
    b"Kk$!==<32^ep+<}cB%T4UBo}ZZP@HTDfpxL@yiwD0k*a|?0>=G!zO-VHzVp3-2I;nN)xEeSNr)6$US_0{PEA%_@5tt0COLI>9hZ<"
    b"f&>BtaUiVY@2hfiI-h?1je$AhoeWVmbF==K?{B|8ZukubOD0$l-0Q=Ce?^_I`35LsHlofi`T5shjD39A9rG2~>#97jzV`DR39BjU"
    b"{{-V(Urx;SHYI3dwOg!~Xj{k+kaN78Prv-ea6B&o;f#nHWlw5fQ;<@S$FEN@C>B*@S&{#sUE#Nn|KmU2F22d=zhp>x!hh$2(erIl"
    b"AjETuK6Kb0kc|iZ;C-9*hSC3@m3&d=8?fZ^pC7-@mrG#gR9ED3lYoo=hVUQ??N(pl`2Sm?QGI}cY4JZ9@c;F?R+G^84a{-BZtox9"
    b"4@NyS*UEx_UqIMg#SnS_Qm7A9|NMB^@ajMOugmJUH=wIBULDULzlQVtvQoaj4qyNLhQ8U)Pw{5+JNx`MbRC%fXQKW$I$^O61jeZN"
    b"_m5vb8ZUYNR=F@heF0tNr`3N$5Fj=b=kK83^RK_buRl%@w$O_Dyx98l{J*C2hsjiw?k*6+7w8`I_zY1F0kYV6`a%4^(hegGWAq>F"
    b"u3!IB;?9^!_5X%Ye-Jxgpqo`Boz7psBG%vjLZBcibS$Lpx2JqQFg|@<A@F19{QZ>vU(~(ZawA8QDEQ8=$d;@+fhrKhog`GySriFY"
    b"p~YJRU`ZN^mX=5)$W(zyC==kNHCpTQa_nfIcK3|g?mX?-JnSCL^Zr5oNq@n9!ulm5GV%tXB=ziU&!~vZjPSU5c({A`#Rdw`Map;X"
    b"6C-(niu3Py|2FoGj|?Cm;k~_d?(*hM?!L0USh({^A%DY_Xl{#Kl~36Yci?h0TX=K-=<=#?5r$5+T7$!|AWGt9UIP=>dyG3-_9Gf4"
    b"HBlamV>Rj**3ddpUO3o~_ptMay^;04cQm>fXrH}%`_{F*`P7GEKPu>E2nVF&nr(w-F1~Ru`{(EIr`Gt&y6g@{{qCt5Bcr%Mvd~*W"
    b"I(pYT`s(tce?E!<5qy-^z6B@2y|;vJzzBvHSA(OTb#!rd)*op_>5QM-aIjl5U@B%%+U$KZ8g!3F*jWZ{U7f%04f-ej-m$6GB`!+L"
    b"9k(**o>_0Y!=6?MkT`f2U$t4(N)St9A@30Y4M9lPu?hIm1S$~VILyk^i^{>1X}q9iFCp}a1-oGe=h=fBFF~scc!?WAn;dRaA`4Vu"
    b"oH2Qmz%ygdPq7LT(Mm=f!z>-WRE-;LaI5(z4G%crY7PD|v&V*?ks&vKDy@fMuZLkb;xP0cOJ2;XTGg6021d!9K+O~AyQ>xZVFmOa"
    b"hn?|lIs?jME!+SoM2M_atO!qS;4W9eoHvr-%7H2NSM#OiE}S1MA~)`&Kn3*O?FZg1oLn>Od(W|W)go4X;4;q(%(!7sVakn#{|Nsg"
    b"(;_(^7f6{szlFVqKtm*!tGVJ7js{19Pwzb~X2`(884<X<)F0wwWd{uAmnO*P0+%~>r`R%<=v^ND*_gNwp2J(&Aps&Zyd|^-q5>Y="
    b"ND+}G#Dip)*zIrnmj=xookqrZHJ!S_ui=OVKf+9JoGj;@t6v&t-EXXuudO%Vj(Wp&>=;fgcalbrr=2?qjnJODFb6Xa2@W^4_O#>;"
    b"gq_@cOv#QT$Ct7AxPAg0oM#yY)(z(j5e`-zhb6HBSYr@#7$F=I4ZaXqba5^)Xd=caNPl#kAnKMGizP;3Pk2yrAXw`<y-99R2*g3s"
    b"URl@ct2xd$qZtb3v$j~1M-bjzBZ5ibrU*`SSnN9Nf!cJ7nf)w<;iQaI;w9~nx*^(T?_fP)>x6*hOKfZo5{>5otXn(_XvS<q$khgt"
    b"5FFb1#mJbhX8fWoQQBFoU<S7m$i)Z<>pNJn9IWOA>L7m$SN9-9KgSPanjj>7msh8kz)HYLRIl~Uj%5GLQpUlJz@yXsT7J;!Buu3j"
    b"5c%USU7PNc>#P8qER;)vm4m1g#_B8_tvEdB--tVf%CJ{LBAK#W;)7m?C}lA5=;I_59ao6xgaLo}bn=c1Wla~iwskkT_twz=0H+p~"
    b"*81~R_cX;KY;zL0PYc&sl8{yqD|oGD_r~aSjOt<YfaFW{8Rrhai1Vy**lL+6t|?X{IaLgJeVydYQ;Sz~U5}zIHIZ_|UK*SFBo`Km"
    b"@JjT=B&iZ6FS7=2V_7S60dF=}OOcz{p1C$7{@x<49{Yt`bykoI6eA&`-p=R7?(QxK%M;WH)#`$KhmE=P?p^#Q=*+$S!L{h4<%bh%"
    b"0%v_e5R^w|tB8kxS}jQB0%GltKb54^jsRTP=7k4M?0%GT#e?xj+SJxrclcFNRhZdhcUGXYudRzqq{0EdjoNGr@)`-q1@m}?2S2L("
    b"crXOWjN}@sc#Z$!6ruF>sI|KC3c-YgauCMb-0cEAK{qQ;Q~VziQ{x{EDERvIKK`ma)%PP9z-ls(Agq?)oWIuwV27a#^l!ITX&e}@"
    b"JNVUjZQxTRV^fm_{32Q`zJ6U3Er!+CudB^u>(zSHdN`ZO)<xq2BK+3iC@=`HwiaOUX#ks>0M5qNqaRENCMq+4DV$D$!Ru7Ci4wEG"
    b"U(yqS^;C<stQIT!5XPy-bfmh!@5I~5Sc@;eY+~!t)Ms@>ELy!<RNbiQ-FW=>=|(gk8#*+0e<%==24SsafDCdQ>k;o~CI9nQDVb2q"
    b"EMYaQB`Oua;7(Q|;NJreur0{%@gT3j|K)=t9>eibXE<N#dsM;x+!(^Qi5*OgL4SC(``$Rc>c8q9ANPS-@Id+lX&ERe@amy=JKwb@"
    b"->*WTi)9611-%M7yxU(@o(^D}fB9v#roPXRjqK3p-2xS+iH^QA@yPfhNdo*o0V%SK^11O;H!g<9$h-yyh~FjSsbO69FDzJ-r)tFr"
    b"9gyvP6mNi0+mUV5OR$U$q(b~EHZu+USglMlKQ`fG-K|ZE*!I;TqeP2JI9%cw#GQ;X)jAcjq0r~XsXJX}m1$6!7L^%zw|7g`{b~if"
    b"SX2F{$=S!{r$!e6h+h6GB!LpBIBHO%atEqh=+2n&z#Avl3X4e{-GRJ_YBz6w8ya{+fyjhKLC_-p(IBjNWenfwEI^1?C_XI6@Ca9h"
    b"5hL&)!%iggoBVlCqL`ucOA`3|?kNZx@o!%m@B7ES3*&Ndanu_Q<MoW;x98C2<*0vgK1{$g@LYrjj|L+n0n@m;gb&9TU!NOiz4NR1"
    b"x6|Iqi2C{V-N+c8#{2p9&Coc9-n@nX5-_{Hq47U956i8J@$Mhu-;R4{7e*UI0psNBHy0Np@r_S;akSx82X5=I*y&VTq<g`6rFkp@"
    b"OHc?){J9wa7Ag4QskC&TmT@&c)z=6K6m<Mq$+?Rc!-~bYLKK(=C<W4`X#fKY_<<arA=p5m2IHCSd@ycj&x<<)_`orq_2b(#ONQuI"
    b"1@yzS%egD2HOz3#R7>>|^z>!D_6mAe6bOl19Hc7{v)mv=+FmJ_;omypCSk5CSkGFc?o<qS>6CY3Z31BzG|rvl<>D*4X0-urA9!=X"
    b"*@A7uo^$kVg>~_W$0?^7Ebdl|3JPBNOqaW%D>z^%U_jRnlMovTh}EL#%pDK`msZSpc4t7^k~JMU1(zAS+E@lQa_D#|X+QWL@z$to"
    b"0p8bsz_qw@XA|Rt`^>Y!ETOsZXOf?jtVFe15`8502OjbNTjEuadW8ocJnoltV1f?8`%0`-vt+IoX6#j~WKMuK#$N(iG{cz%XL#a$"
    b"gWt>IcreBW!NXE*Xml<rKMCwdi%FiRAc>k<S5)2Vwso_<VaE}O$sa5bTEeB7K!SP=PHBPict?m>72s7XU_*_s!-IH@mR94iMK!Q_"
    b"tWei0<V?`I&a~p4$?xf5YwaTF>y$XqN+cK_;Qxvdn$uxcuM`CXa%vr2oS*dHmQb9W!TF5<rrxc*=-AY@!X4H5N=9QTD2jG2{IK)^"
    b"C`u^+_DphTNFkZ=ib+!9BVWbl%TrgZ1J|Xgwqd>!oSFg%UGEfFw&G7WyU>~9%ZA=0cCFJP4l+)orCijg9JWv{0%#x?(UTB`Q4|1H"
    b"wi+k9kJr!$%5f|!AiGxlBXYa-D)GPcu37veOdClLP2(RkZy({DuOTxHl>!p6qS{rgjg=2_>&lW<ZhM~??N+_G=H65e7>P6T@M_HR"
    b"#itD$YNUo;<zdsftK0USra+rZ6hw;1%<`C~F)hN_G|S)n9-QXHLX{Ul&I{)2zF9)5%m+OFLi~C}>z$n)I1Eu+ZW}L&&vPGNqJatW"
    b"xifF>?gAipe!IK_?rymx_6?PyOLuNOcsA4;^tz`46VJ~27XS{<ka=hm^(q^eZm_%Xp4^#na{0E4_Xexkl3761U%L0J867Xsud%n>"
    b"rAy>8DL7cS@!*9kduGYT3wJ)e<Q)uh+e$JZ&h)l3@tmdpJ*MdPLNaccJ8l7Lm7=@PA~uaBP|Js-wn*u#ZA>w>&_s!qZQ@w#s2adY"
    b"gxA#?GfdE94^Hw98g~>5;q1#V3yqgv5f-z_^Y0OZg}U)VOYkfJ`x>bY>Q+flRKtD?NQA3KB~}nth05LAPl-12n$Smqb`7-hoy`9k"
    b"=dMpY^=i&{I1gU1T%qRKode(Y_Nt#*5#SABjb`pHU1fkoITQN+vT?D%zW@SHMmD`N&|pGb86i5LN}r9MkP|5bv~yotq!5%+WPx+}"
    b"yu9<#&d2#+-}04HWc!4QIp{}uM_lLt?OWIZESq>1_apN0`_P}u-#@I}l`0pgU%Z**6I!X+6KFxcSOqh@Z;3S`-UaRtbRj3+{sr5m"
    b"ODD81A&s8+BA@x|-SU3M@B&%j-RSJ}lHTm(-CC&*exTb?l&zK@xU_sFO5m(dfY<f`8Q^>fVG_swQ^{CD`JL|NrS-ly7=q*j7-mXj"
    b"_}gFq$r!^1GL9~<SmZi_nGQY2sFrKBU3)b#cR+vv`NaZ(1$Bp`-oOHZ1+ckcRa^VkLG4g4aoPW-cgh7a>+Km0Rs3kwf8Vpd?jMid"
    b"LGgO6lKAqjM?w`eRa2El7o+Z}b$l^GL(lp_;{9p=yoVoZt%lyIcPRIzI;Fb0XQY7ZwclsfRxlH_sSCJk=rV*hE{b}927p{`K!PRk"
    b"2YY*u-UqKdcl}!z_QgZl4{rBJLMboq7JJ8DNcT-#34k5r)zSQR<%M?ytx#)}Ve(<_jk9-uDH;!<arT~HSLlEI+7BHM_n9A*cW`mZ"
    b"?7+GjoFWRSo;*I5@&3jE8eVq%`@Q=;9|-B*^l|T@3PMZZx#6C<bMiHiR!bPQKy|0lI-Jy}&FbNJzva4i&1pII;bEh4uzzq^wJUCO"
    b"Je}5R?&0CsZBDCht<q}LrUwV($@E~_IH;OC`fVyeJTP7w)k>`){?O<C`El<XRiavxWp+;bgR`%@gPt|$!H2-bjxPZJ3xSE9x2oTj"
    b"3*SwCto>9(9R3ce(s%!0BD+}b7k7@kgRgK5pI64!TCHO4Tz1cUG%24~_iOd~zIbE3;dj$|wE^!&cq-zHMs0HFK(#jmfuQE+u05?!"
    b"$1td?QSX@E96IBw(=c}~2Ho?wJ$f~rj;F0db7vrmOvkOp{((tU8<2>W=xp%5SFc&`Yb|Ry>JCP2!<S?hM&jYI%J*!$#G%v1MN?LH"
    b"KEZ2-m%B)53Ds81>Fxo(+4=0V&*X-e)OOdwd-#cm*XMXQ58#2=&Vg){cXkHuDg*+2A3V7Ano;NiNxpM;YvqbYtsn1PcgANQs$=?R"
    b"T?CGIdw4eNjC31-hiVx(8*!z$M`pHx7dp>;FDvYPL$Zg3I!hbHZ9ejr;ZA?pHAp-Fo_W4R<v6e!-3Op^b3EROgIfSYLiPZ{P&hK!"
    b"fzgc6=8?@1@GchUE9o$pJpu@O*n&N=7cjDyC1JzqFYkb|;^Z<ngIj3m!i@P&xF_s{011a9T&eQ?L|QgDcfL<%qiEtla}4L9&0-3i"
    b"v1MF~9ZA#qkA8gE4w7HAf>0+2zY-Mxd4aIS$L{<Y)=F3t0YV9bcX~DK{{z43HsB31aZ#xnm7;g57}xx!e;E}!sHk_USdHJInH3u<"
    b"T^`Bm2Nl3$>Z@@Cn-Laq?9II8Gs`yvzUyKuN_9ovdxDjN*K^<x>^U)PIBQTlK+6-`Ti)Rv>$CCbq5XzYZS6`04^1vzkjqwwOMmf("
    b"Rzb*8IgR$U+eioSB!GjmWDG9OG_)bsbrlK(4FU23bw`8{(E36&{6DDmDZu*t#hnZ5Qtr^Pwz~$zBXb{k|F)3>;k(^AY!mI7uRNn?"
    b"an0LCy(!zSIC^2~n`JNQ9mo&o{@fMy@J2TEnlE|rem8;`xYSd}we-f~z+?&0y8bZ)fz*obM%#2Hsu#$*j}@gl8vm{C(k*2<l~pQn"
    b"OPeUdSE<w+D|o2aT;0^5fPxYYu4JH95B)3}yI)dYBgBLQ5sz;j;fQ|zLqxp7)fjJ)Uh>X=8IeXrl3+Ctl`8|#oyde<8nD>&*u6O0"
    b"Fb9Zu&a(sjw(U48q*H<b5miNSf+_<QbZ1jhjj5n8tq7GPfq-2$zINGJA#lHUoyY-U>H?w#E-8l<5vRUA*xro1EBrY@qp?ey5ZZY$"
    b"lPi)w|Jac?xAIaA#2vDn0_j6DM@F+Nt{}>*FR<tn5OC0vZ8dk$e&r6Y)k;R;&iL|6qgpS*<G!xxkTtN0dX|B11}QS}9cqbSN8hgS"
    b"9xHGimt0cnwOtTc^|{k-v=hx$XwJE#Lb+3b1F}{!TE%U9ay9qR4*>}vv@W6VRtT5o;oA1ADfK(|CF)1Lm|;>)79=#C`$f95%rYy7"
    b"QZU`kbtdFl!{K`w*bQTE0;fRS?qkw<dNDzp(_j+UvV3k_&|#}Knj$qUL-I)qt-;`)4$9>xkcUBL`G8iAcodTTq48ANd#aYRrvzrJ"
    b"L90~|h*T?*vM2VgLeo*qz@)9QY4E<)U^B(;=~d<$0{0PL#ahlP#xbgqMyg+hShdVfF<#L1bP_q_)~jXUN(RO?cuI58=l4dPSQluL"
    b"xP2JN@7jT|rg{)+_sy(+*@@A*KOn9FVip96tCI&oJ!z?!)rCI0hsZlmy$6rpWO=tYBc+{KIe$TyI~pzBXG+RjoZcpOc@S3hPpG@n"
    b"zSZ<^wTkv_T8~w$MPwL8E&4%7@KoO~AvZ|>wx+tzl6#9LOL#jkyryQ!x-F_zsh8N0C9^ILA+LUoYPK?K3hRq>RV3t3^?Gh&>#FV7"
    b"b*qS@;UIp?jcOubrD)cPDA28|By#X@9~uSR=TP&hUo7X2m(aXUqpS+T&g#SL*`&Tzrs*NcqG`L?+zoMt`oeIvKzRcdy4(W#57fwi"
    b"fL}z8CIRUvp}p7@NRY7`x7~?q!e9d$g;)oQ<iQY>WG|%S>eO92cgi+?jI1<>N+n{OCAYU+0eQS8HW2=~QH<X?IinH;L%1cN#R$m*"
    b"?z0cX1s2#PpDy74c9qA1GSx-naR*PA<Q%8P6Z6aqVZ-0f6DE=%Q$-#c3#X{TeQhXt53ivd<CTG=PQ83(Na1gb=C9_8%Z|0rqxV<K"
    b"(3>C!xa-_`3k2NG=vT}$ZRS6sJ>)7RWA?(rA#^2p3BNn^$b!N^ViM$0Q)@#3s2}l--tAo+I*vZK1p%ah&HN)*e*GF4`eI~Z2>*jK"
    b"Ye(})>(L*agrrZ}npsqC5j=5ZVSv-rHeQ5;qBsu#O!rKaLMtmW&d^e8a!k$;nsCfoKW4sB8g-u*KJppMyMP>;Srjls)Jm+xSueHd"
    b"fxq+}e<oxQ25sEI>4>WNmngTsG(f~~N!x(rsciI9IG_o{UMOT$5{xG3b{*emMX3V89rPTRhDc<NNesA8EeowfEUSQ$3|;()jf!S="
    b"Ng1ugcKg=MzwMx?#_ruq^{i2S1c&zBCGm?40qG}8BL;mFui;I+qNUowvsM01lu>O%8TET78kx9<79(SOLpcmQ$|FLA;<COg=(A$~"
    b"s*<e|_gNKjgNcGC{E7y(E8u3(*bJP#SS@$`>F(HH%_pI7!ZF0PhMC$zY8GL?aof>IX(xW-D8=L$qW@~L7=Wl7^&;i_%67sXwa!cq"
    b"lz(EPx@680>n5adL>;zgSA)cPR|>O|A$4LI{C5JTvbQt`X32>6N7zvU?I{$hNQer&&@YVxAPc)7j3g|b#N1P@orK?PK9$-)sYsm#"
    b"o0r^<B1`-ju~Pj`QY^XTv?tcDxfpGha^?3x0JZSkmCTvWL4as;YY33HvZ`>}IrrBs>Uuo<1O)r~w;|Z?ibw2E^$CbXOxoOiwB#9K"
    b"-P^!o%w3IF!=p|7e7TYIBZfgyb#h)ozgG)1a<K1(cJ&Km&esa5ARoxxQD6~L@lNf)upjMb#m{kdyp@L@m3!hcprG*u_Y^CjgZ75}"
    b"zY@JfvfM$_n#i)#nW5tdmF96cN_RlaOG$*bk=%52L=jO^a0<$WSh0J>QjBOR<vzZb6pU#ZzvY%RM*tdT8D_!a<DkHer}>jY;`G#4"
    b"NBz>5Nc}2ug%18x)Fzib$n`q~-ME3vNJqTY+|n<t3YzPvrSwLOIP~ddNodL41*^NECA8@-DP1ZR#=Biy5eCN>5IQ`eV2&0^y8BqD"
    b"f0uwkZbgTt(hgx{p86j>a96BWbtQ`j%eaSYCN4VS-meOk={kz1Y$tQzh{!hJu!H`9Vglu56#6&;tC$EFz;T7#@@?6e+4tj#-OhJ2"
    b"WCz3I7lyaw01@0g>})r@i#-1KkX4n2IY3unZ{zj1i;|WzTjAv-VK;^2S$VT1Y)3KYe9xxyiNeySO56@EBL1ji94GuQ$)4*5bvidY"
    b"UQN&juUalw#r?Pt&XteqlyHGOFk_TBb@ouPPIPrw=3i*#vzoaDQ}E;|THB{$`SC9D<>8*>r1{=RaQ&T5rCcpn;~`$mMC=Q71KUZV"
    b"iqHn&T15`Qc&G|X;?#ZgzV+s6XmziS`=hqpA|L~k2r*sF2ohUa;dQLW@_%kf+eUFaOL}v1#pRn{yy%<lIx~`Oym{PzTnayBvF*f("
    b"AzD%)YohC^<QG+i=ul>r)R)zK4nyeV9#VWh>69<gu^9b}cc2(=JacKtm_A8`Sm&dz)P&p>jkgket;ST52p*#nX`Vwlh3j{L_JqtU"
    b"#0$l2t4b^aIDRlmR7-J6FQt@DmvqH!jy|UkDPRnV{!KAh<ju{3IBEBzyKkTzlJk6RM6X|IrzP|t$AD9vz3PrU22Q<w6&<o!8v6v!"
    b"{ryFT^y1NqW-Qq{Okf@_i3;>~Jua-{(A$Y?paE4jx+kOF0FE(@wh)vy(FqKwga@U)T)OuQVRZ^?o`B`dY&der6-kJ<q|9>RNOqQC"
    b"{GKRpyxRyCNxJiUNecOh@*7$Ij1|m6h-hhrK|o1b8kB^6LP^*cAc-k4_hguFu8!aKMrJ7@Q;&COc_V<pMqy4Y3JZp;AJbc41M`nv"
    b"ynGO>a3`(cEh%-RVzt*?|1+H8<^WsEz+Ob%!=7iyu_~m5q*BI7o_B$l1#!J(#wgwuBF*0A^F>`$#2Un!Edt<298_%}tIAiT!c#v3"
    b"R4hUvX~5mku@@A_5Km*Y4z|(AfC4Xy%K#^UBfOk*#g-NuGwEu?+%TU(=wZ0TB^6$TMIlUP)-5cb7j6NC%d%ymON3>mWX;6cKnuE7"
    b";>KyEQWPIXw~LTw8)3M*XJ;xG)#rwcm_bHv<xjYA?CBa(Y;%FuE-X9)w+aL<DBx?@Rufo`z@z1by@fA}sXO$!^u*Uy`5ib@;X`B@"
    b"FD#mtp7ViC-IR$nS)C*(Ba#RQv4(>Z6sjq<c1zUHMB{vdf(mmL?4d-V-Ed*!eS^{;bX6r0m{)qd3RrPDk-UciD$S0&BwJ9bLie-M"
    b">S<m7bV3Dyj{EO>gSW|G6lw_3@(K-t?4cJkKU;x(#{z9=t{L8D_AQr)MFc;efNdr>zh*At^YKQCdVC?k7Im&2%sjMer!Z76CQ?ur"
    b"DkOFGq*gyYMZy8{Xiwc3hI4xn-ucKQ%t*~k)|laHIt6k_aRb?)4_09|fsOFsCV+t)gV(gkMocE2u)<ZMdOkw|9KQv-j6ypl1cU21"
    b"+upuOp8Bd{lCxM}6Qkp)Rtcd6q`$*b7R(beJr+i|%tOdHhtX2%m*H*0T*FtJa*{eP!f4!`e9|ut0EHfKCLx6o<G*g#Z;Iljng@DW"
    b"+y;qKf)#r8CYG_7T5lz9CB(h!xImV%;HqYl=UZP@thlHxmRywl`>i>!PcBk1vG$r<*nbcV5L1^x0qyN4;ecA37!K%yyiTFzl#105"
    b"WOwoF$*Hk<K`xKr`~Z&amW~E{$sE*+iDs&gT6uI4QOY)Phriv#M*Y%<RNRgnqZ<JGDLe-L{5G=YpfJQhj~RE!)O2}gqp3W)4&taJ"
    b"I+asFCILv~3P;}N=?S(=#yFZ)3atm#U|6?BeIQTQ@a87V1d^!eINJj9*Y2jw1!Qv<H8GoZ5t_l68*~(AZ0Sp>g^!jOnl0I-amH$9"
    b"uP9z%i7|Jyk+#<$L&~%~M(IfYL-TQ=f!|VDwH7EbI$=gxYD|lMsv~rC!Oxv3h;jZwAE$^+CR*%dbOQ>c=AxiCDG{X@udmCmLWxBk"
    b"p{wbPo+LR{frp#8(t`K}yT~+)#w+NX@sAOHNKXX7u}!2mNiGr-QHqbPnD9Knc#wiKmw!o&rwDXHeNe>A4Kg?%ysN}~UemWLk%Y;L"
    b"@(x90<`Dd~##i1OL*;?^g8Y<~j#)*6Cnq;86bsKsM=13pS@4zEwF?;J45RMA8&Xt9en}b>UY$-P<<Jau)J!d$P8Npf0HlvcN5>_}"
    b"MAN1eKQ*fcr7qS2`||R4_)ke&kWTcol)uY5>2=QBW*z;Zlynd2;Iq8z%yxb2oga%EKWpy#<kH7$U<tK&bRkue*B>#>@@JoYc7cxW"
    b"!2U-E;Q%!wLLAf2Ltadhj1d}zpJj(&-K<YEqlXe>N8;6Z5%{R8qzJR~P&}o|J<9^m(KqLQ(z&KrWp>}dqp)P|-kT+J;Vs}_(X5$_"
    b"&b+%j@j@)U3*~l!13;^8j=&4GVwXf(<U{ORC+Z^w2ZcVA9D9MTAeO&cE>=svjm989;+J>t!k13<pb{ff2&K#$5-l*dz0nf79x*bZ"
    b"*2QQS1TS0yiy2(+VvOhZO))Wzbmcae(fln3T@z)%Tn<FgNnH|)o6QXun<Y9nL=;z@)G*kxWnnM^%PKqm;<->%CVVHtw}}TAT|o*="
    b"T%h+J<1!2wZ;dU&=dm|0P$+eUu<ym7NaeO#;LkwD{vj_%`x%Fz-wn?waR}WDN4}Q??~RSOX~?4c{w&-RcTCeq%e%iV!=5B^#g3Ws"
    b"ez}Zsoms1ev6_X&Up(K*7xAnma|&#18w+oaR;;7|+P(GtiHJ75hcV#D$td$$R}bI-Q&BPs6#uvsrD-WD)3+w{^ffc$G;R2>E+BJ!"
    b"S<De28M=UCyjq!v!8O_h)_0aJaQPqq#W*m|JU_Y<#)hujjT_<xO`I}wLo>bk?(*ZmErrJv=O-`<=m_pPcc|%@|Lw2;j9NNC3u84`"
    b"%Z$Z~qTze{drU!b@6CO@grrV1ZaDD%b@N6<B%MyZCk_{lWhiVk6==1qjhkXQT)-k0#^!ez;=EeCuH5JokKx1WG@rm}zBa10eGc_S"
    b"Do-7Dal?3rR5nUZ1JLJ2cX-tAn?<do$mD5I%OYckNx3ydNyc=Gog7LM+tstOxS*^@PC$$!2Si!TF=&K^THk{CWgpt+$%284AVsRO"
    b"XauU4a_g(w&B}p7g;?(pA8M@)Q*#Oe&&pi|aN-D@K%(^V7o<w?+XV;_rXd=>N{m_NgVCtO=Ef!~jZRQjA{cjkhI#HVY(*J<)@zJ6"
    b"?ON+5ZX2B#I#&BbCu=G<^bM#A;F_8Rx%spZ=s8`2NonWwN!8MOBwudTpJ<li-H}1p6A{;G5mFJ?#j%T=_lrsSMWsegLIr&XizN;%"
    b"rjfv4A|I}oD2cs6A_1EGR%^ieV(bleXOdm&7<v!}{e+?@IjE`x4$<T&FHBcT9HED)-X4n;6upxaqQcRrcY2cKE~24z#9!IT4*wCR"
    b"TnatY^(8J-x#VVsMH2YaF(o^zZOs%gEH7Y0736Y5UucawBI86_+d`i$PBH;A*wI&`6rFG#^Rhb}X3T}SN2FNiz!U{Gq8sy@rO3CL"
    b"-I_azAmB=Kfx*J%ZHx48=1@8cQo^xWaJ0ZZz{1yR@%$u+bM8T<GOZjoC$8H%Y&Pur!L-$^jVt3x<pADPo31?ue#SNhfRp}d@4S0P"
    b"(I_}hhKTY)`Qt>PLGQGe5hvu<Ti&h493jLGeh3em9491jXCO_u;hu~FwD*8e_b}Z}yj21JP5)erBhoq?Pb+ojpf$D+_Uq1J#csM|"
    b"XEJuD)k<SL+2611*P8WuvkIjqjoNfNIm8rw_38L<(wywKWUv3!KhmR<*v(4CZA{(j^bjVdKAE`VrZYaQ9Zo0XgZ*l=(Ku|5om#6|"
    b"Z?-DV!Pu@rCn}A@>J)Iotw^XCHYb8wX*o5wS;Yi<(}OD1IjoHLE3In1bug}A{1dyjf9OsQr-%E8ExR$THEgFk88=!0wApaRY8kqi"
    b"-Q`>B<g`0{r@^lt)SNo>t9sC?RGdkz3O%h=8&$_~r?s)uY#vTpV;FeNZ8V#9<Dj`;Z$Q<3w>GZr9~`K;5O5Pg8=?_ioSY1MBl^}%"
    b"e1esFOW}C-8}(M~L!WU@#D$O;**~++x^Md!1!8Q1AO|n1->K;vjxLVAvQCeVN#Dgh(e$xQ!G$p9sbSVC)y8hEQfndG16T!ASRaE5"
    b"Mp5BGR1}UzS#peyk*Xq5PaEwk>bk72hsbC|aNl0_tx^B1H?W3B-P0b0CE9s=)f<j16>{dQ{`oPbnKa$m6vyB!R&XwubWeNl<6jgq"
    b"ROST31nJ!Q0N`P8&~psK)FYl1wgSa5V(tydP+@BRh!5?`!T2Zhy4~Kb0^e8TFe?<`MCm;-ql<KS!+nUorvxq*#|13di-lksMD{Cu"
    b"0lXf}LSw@Lc^UY(fqj3kP6)xr0)s3tMrF!CN0bgy&@ysQB7F(8bd8hU#<pMpCa|JQm2Zx;ds_T$Ji=jtThk4_dXI-ZayY;|ef;Gf"
    b"#e-XyQKO0BM|7?}1Sv&!{!iUg<EcUhL-WZ>de5>C4TbjO-hBBb2JmLT@YfhDo+9+AZ|wC-ar(%Qtd=0~vBK;<%YdrY#J4H~s!K>}"
    b"R#aGWw&JPjf!f8l-HyTE_>x=1mgHR-dFN=1KCS?=`J$u{pa>Oqb?5VJrV=x}WKBA$aa`lh4?<!%6ZjI(qq5!R<PK&C%2*P17@xjE"
    b"Ong~F3C4f4oE7Y?dyBc9qyp#^**l+Zd!->M5}uN{_MO>djMs_6Dax4k93w5c6I2Kdj|Bt8oRh8v!VZ)vkyMDb+Jyuij0H-+47>*f"
    b"5_-aI00S8<ZEx-dZ6J5I9<VMz{dZw6mr&?u)7P0d$7sEn=?K;-y8aOSk+6ZnWlXjW(^!x25-LmSQLEa%N$Qy;ibOP`V<hSRZfeQ0"
    b"bUisDw-Q6*xFSPREihB6n4)-Kf;?Uvd#R6t#+WrBZEfH;Q6|5#<l(m%M4wpaoW24UE<vFC_=~IcT5ZZ)vK)oiCM#$qzMJ0xc`=Qb"
    b"S^ER)m1h`BzmPoSL0sjUDbGEEUy6$dawuem5zTr@G5jW-&W_OA0og9Cy9N-f_a<qngafc*e0uEjx+btD%}__8Xi4k2g=#5QQ^s^t"
    b"Dz{V~L#~S#lD=r%Jwv3-e4RAYu@;=Z;2k}JZwCDsW418hnBwVIHccnua+2@e0+}&`SEPhMqCT^Y#cC{LdJ1ak;<i-*AQR|Xk_o+H"
    b"+Dy#f6(xq0X}`)$MGG<1GL<MvGH%|gMc&-;hy_`#D_yEShaxEzr!2gQW-O9FQn6Pu4i%EX8I%}>$VG&zQ!_8ZNctdE3Nli;B3VQ4"
    b">jjVx%&}!0!NCxG{J&w|hsR|D%B!fHfQ>76X1Gruf5GTZxMCr!pT{dyHZu+2vj##*edFW!1C67$^*CVaehdC+Y5{pNk%}j41ljz%"
    b"I;aGg%)<%>8Y}X`Xlyw?CiX=CJkAmQ@xL#D3fyD#MU2z{l-}@Hit!0&KAPGB>F@&AOj;m&3o9C}_*Ev08MJXIq(y;ZI-x=Y;~E9I"
    b"Hs&r6>geyDnyv4i+^PJ}lmiFiBL{!oPR`>^5ru&ImJ`xL|3u>TNROl`wUfhTZX?#=6w8pbeTt~$R;Oi>s>Bptv}lTN3%=kEFJ`Nd"
    b"b`hVnMB~?-XK{A&H=HT?2THaoDRL~__5jq5(+uutyR$X-aEqT{`a`D2iN5L^c@#cBV&weV<fWwO*PpzcJ8^R(vYtU7Lz22VX(e;r"
    b"p-N{>Y0yQ7OCVe$wbTsbKgZ}6lx0CWs@YE9<NfYTMk}QTT=cUHHMd4!ZYlP4Igi7OwA$P8azb<`DB7W~DR?MKc5MB*a5lG)rFq&Q"
    b"1TsyWh#1_)D#Y7!MIvMO3!fW_YetwXJZwZr!ZD?Gow7$LX*1vfKj4b8ptYmV8U5XYU^3~U(rKELagHRlT{k<MgpI6Bt5G`Dq^fY!"
    b"6``W3F>wedA$wYNnzx30tRXsa1$eENLvK<ndMT6iY|j(Na%^`pl-N?|&89d&%1=)EN0>~zYH8RCdpLt=XX@Q!ng@+vRk!sQe9T~i"
    b"bS+;%6dZQ!KEcKo7|SFCV_;(@W8tzYQxPL$SZx_-SOj>ig-KHCf<KMAZ>_8DU=)kJ+hC8(LGNnVJBA5-+sEMOq){x00wq!M0NwW~"
    b"(O8Y&RV(#|de@NenvFF?z915niL#TZzAN9ko9fpnssa6|JEDF=zH8Jc6=C3&7!#WDV4hjwuGXdun3RqR<)0EgqWMj7CbX3Gk-{^o"
    b"Q~YTsFNTm<akN(fso$|@E-Q-wi}~uQlid6z%Cu|EoJl94v(_UDtrl)jKtChVS}`6EC`Pg3pQ5JWd-RY9RwTN>$wcXAyZ{Xdz6z8b"
    b";UoF7g`Gw*qbQFZDrisfVw@n#LOT*XxhTo>1S0?y?(HY&W2as#X4beRpSUO*Z+s9ToB;0Jf*mx^F2(yDDFW^v&FC{x;xSkcL76<}"
    b"0pJ1}2cB0DcQi&&PZj}oqHhdOd&63#b!3dlM!8yTbDHa2N@Xi-b^#G>%7B7duaS2^+QIp*W0}+_!oT#^#E2dROm;+34{N-uDvc89"
    b"a`~xB-<p&4>Ji$aRU3;s0t_lS0oXy(1(`;TWGcKiNAEB9E0vmgQ&u_Ct}%=!b+U+@Slp5LbK|HxYPG6$LtYOc-n?CT6Bj+nkja{J"
    b"ra<5jJ{Y{qan9ZypY@FgDCTc58!mNR(3s{SJ&D=auf(2e`jb<or|P-^_o??=kC&=0W;08KPrR<&7%z=h`n$6VNE()|_OXxSRrqXS"
    b"81h;AI~=tWkkaq%@Ph^OsoId2`>Nn<b#J4+OsZ5w2H8sw=!O+8JV6X;JQQRG_gWS?i`Pn&PuU}9ZgLen3!tz&vBh3(Uv`XoCB7P%"
    b"dq_on!t(T@kR2mQ(Zp0tj!jgjKna-xw~SZrBn}h;Q`|j%S2n8O0he{%-Teo9_b-**!`+)7E2V><%o2AGCbx_^Ef<Aij#YfNhz8R@"
    b"%`%W`9*}g3s&yj~6V{2(NVM#_Zziv~<}ASL(5WUP<I$18&VZ@XfLF;wq!=|vv5G7{2Sj@x+-D8Gh)9cbjfN_NBVhB6d&4q{@>o(w"
    b"DURIAYa3}UQYTYU4L|<A%*Rw_;K+<aBT-p+(?`Kewc4CWNsbvkWvO3!Qf)gFNg-wSZ@rB;P`TF#PHX}+C^8Ru5=;g$i=D#M)mUul"
    b"M43$h;xnahbgdVe-NX87@5g61zfpl7Su3*e7nmh8K@9YgID<$%syjI$(h4S*G$pHBDH-X7iLe=IcNhpnRv{H=AEZN6s0(AsnC@aD"
    b"XbYjKGUz}f$ri7g9`5~#ifN~@X?P~cS>VmcLwlWdZ0scIV&YVhYlE*cCO&>Z6=H`Po+C20ceR;aH|PAqL}q+$XAx(`o2A>MEA$Cv"
    b"%}(_X@3kp?Hkm?T%XC3ruVyNp3erP|RQ)jX9F(8)sugiy1xy!&t5Ga!u`%!^t+9xW5x+7}aEPGOO2Sjl#L7W+Q~-`zvza{1<fm#5"
    b"*<UluYF8`pYnD47U<%P*8P!HBPB(buTObpSnM&WN_>DME);;<l7P89aZLXcnJq(pq&W&C2$<PCyBx(v=AiiB~Y$0N#w{|*}Ib}&?"
    b"Ngt%k)k2_dl=Oo*nmvrBE3)^7C?la?8rr*PkXTveuwx@dM=Tq?fTH9H9S_Z}Gjr`gs0t-WjOS3+(NM+5WQ{?!&gdB1aS`!NNHMw5"
    b"0rY6D@jC0;t~z?#6llHDDsjpmV!Epbl_oLYjV#_fDefiWna(m=tQ}}A(#xik9IXN<k`GmLn@)*=+w`Ck??F1%MqXDct(;966KZ3}"
    b"cKqnh8D4Vy1Ss(?IZ~dvwf#|qIv30qqlxnnn}-AVlHK(!Vxgua_B0T2d?fm*n_6wv%}S&FE61M2;Ikr_VlSScssMwiMq%}%8xK|_"
    b"$&M(W9&=re+fRdyX$n-VR<xoP$e%-vZ^Nm#8_}v=psH)gF;%_4_k0WW&#q*%$^L}HaCHb`1VZ<GR8To|YH2I!%U@tNH!?0DT5XC>"
    b"b%ZoK^)Tfd*>(>uM!lm^|Ki*_?T(J#Sr_N0-<rh@hY80>&tVc}Xj&1@H9No^$vP-oWd-$?q~`^f*|f4UMF`Yf&1LR@Xo)Ew9(7p5"
    b"n9mJT7aHt%OFK^lMv?IvC;q)RmyT!ZzGZ?}5@tx@*2+7%5%z?AaXcIzy{sMNA3zpMm|}L5^Gf}Sab_ta!dP>;CWg^PS-dM5+<X#7"
    b"lH_xkleHu&y<XAMpgEtowG5+6gtYaB=-DfQGhaq>G2iQLM_WWR<K*U#hy2dm{W7hNTHj1#j93)<j4QUJ>U%c}z4K5!ijO37P^c7S"
    b"YAV&0p_wThBn*<H`MVYo%j46WvQZYZFnDjN)EY5_(?7hDPiZvMc#CL3<8|Zq=)ZDxF^2W#WfgNnu->e~@><fybdCPaiMN@e1Ux{M"
    b"Y>QZ_EW%K&A8g`Gk$I1T9Hyv2iUJ)ZC=k9*&iv~Rm#nU7UFrlj5G1xV5YGOXog7082nqqX3JbP;^jYVPYZFpfXFz674Jf#m^)wal"
    b"*HTkgb1Ic~E@8?cN<6$u%C?9m1=Ce+gLFONV`tc$Z%T~SXC%ag>5h+yP*7%q5hv*y%hf6-yiz-$J$>Ge;SnDsN1UfVkAzb08)w9t"
    b"u8XN(Fd4=!!qC~8HSo7q=juxPsBgi8wW`+&34F@zn*@;RSO(<GjUKzrO5s?>_8{mPcetd#Reg}OCAo{xNuK<CS>d_vXzyf<KZ(h5"
    b"BcL8HwGr?hJEeY1YfQC{{bNVERWu^yP$8zw!<I61{sO=sC4i&`DQoJv&Q^T!Mn;$??o*jzq%vlDQb|1~IpwWjGB+&`0>w>Vo%hc!"
    b"PkU#*^ATVR#qS^wr{d1qlS?Fyh>oroVeI6}?^3}e+%+TagvUa$_|}e=1M3UnKw__^2o6^uZUxUtEq@B5Ww~Oa$hAp_7Fn<TXri%M"
    b";Lm1mV74*b<kFp4x9;2xJjY^75{u6`${jWZbg-8GV*O&6Pu_y^Mj*(@8BRE#S<KAvx2F6+F|UZnY?H#_CoNF(O!b`N?cD5Sqi@1y"
    b"1`e-6B7K0Eu6#?3dv|H0pDxKt+O1OTS_&hxVk}qv)=6^Om{~zYfS@D*x_JXUwi?@tOcBaGc)=1Qx3W<Mfzr+^%@%`j2vY-yK@c4@"
    b"6Rrm)$#L-_F*{OIWa~?qm*g9lXeLTo_AHt)i){7URCZeCjb_mze-slUIt9W?8*s%7u_>7_x0fv?ict6!%cTHrlPCkT#0f97C=eL="
    b"izSj`rH>IZKSMq2b{?Hcq$L!RP!W9)b)*C%3H=`p)}_V65pT)oCwxZ}vErld$3R4{Uqy+FG7Nz<f@FzI&SIuGX7$2}X|9K4n&t${"
    b"3f~L&%0ns6!@fKk4NixnVSIrw8VuUE#TZZG<~W@tFqf0ce!WeGoMG_j@yk-yjazEvQ#wttDwL(KkxD5habAv8jZsf6hAJ#cPH;0P"
    b"6TPJ<w5URblT=z-Py)g1m}KTBGhFHsdF6$JGA<M*y=-NU!Dh%Zv3qr#OR={wdW_AUB@(Z>lTOCe=Cwi{<vY=iLM!c(M-mNsz?cGh"
    b"81zI9L0NKIVj}};uVcRN4@OtrQ>**FdwOv$e5KDXM%K}{N2fijdvtU)=#F~1lcObqugOI4QE!qa5P4A0Vui$e39b{}!Xuo7ElRHa"
    b")V(`ji97fN1V5ZW-TBnJ1(MN7D+$#JiI_^EEi_-%0%8nCBu}4un;lmv@Oa0#gg*)nH&3~N@N*gXym`S4#wG>U#!~I1la?gd30JAO"
    b"H!arW?0I@5CA=RjW_L8>UCiQE;}lX1fIbg#`;tT;ts^Kt^KUQh0QjZCyV2Px|BS432dKwF^)31VE@ql{6*5UUV<E?YN5v7)T1;cf"
    b"akHMvxfv+e*?S7%)^hIbAaJK)BG)LP4L6HY6k0K;HaO=d9|24IR?su}RYI5aAWZN<_APm3*=ClKBJu@>PLPcO3J?T^84rAq%%7Q3"
    b"muR83un+}RFRpDvP9?On3T9{#zrbZEujW6j&;SU*#C5bXLc*Y@nO;dSS+|2UWo0-kqf%l^QB#(~m{3>%va0QYsDK<oCbkr{LglIJ"
    b"PN=SmH?>+$cMq65Ud({?HYwGPHaA$BO*lfqwo%(Uj)!!yQV?y>5XcUy!(rwO&NEiXo(){6z+Wv2)glF=CHDw{O+0cLdRT^2v0(Be"
    b"LeSQo`?H%!l+E=+IEVc)Nks0lS4%(eLUc+*PiIV<;sy`yDv111BzO^zNQ>{%P7=vfJee4&!1MHt3^emf!Ig0zImyS&gF_T%8zun_"
    b"^zcO0NtGC*I6)&!6)(yI{>#<b89eO#XkNjncDo>zk<cVOqIbvc+_~GUpnqnhp#Mpuy$Rs(NQ78CGliotiA|!*a7HZrxvn6Ziey~z"
    b"{S?eNSeq=5TNxL<7~5U&CYo|>PUG8(ol1!#OT){ozb@qw^|y=)PFiuiyfQ_+pIxBX?lLTMSfCY5C<?wXqZlCwcbGr^o+9IC7bvc~"
    b"(bNZ#)rH5$$1=(#4zhKkx!7|tGY)TjRCJJPj@ahjJqI+JKJGnKcTrS#!#y*;2wXLUJqmsKgN%-3N(ohVd<$3XfjjX6VE{tzq++89"
    b"A4|CpH9{_?k0Kq5g{7mLb_Jc;vFzG_n4(4zZ;`OjHZdDM{xbXc3m$W~E@qTwm%9glwz~J`?&`?^R7a;@-j`87-E{B)(RwT?yJG(&"
    b"WfvQG=HA-QGr7s?bU#4^VkDzP(I5Ng$GvX^Er?O+>o{!!POLx(gqG(LlSHdXO>JJ!c%|Zv?7ZwYubGcZp!QC56L2}Wc#C&1>>G#{"
    b"Ky#8BzAz*eM^8dYXo)SG0ndqxPFWA#*>hPQT)f1@{#h0Ru`Cp9LVxz)0!zXrR7!YyDpMZGuuv3XLg^jI-q71ZF-4U{8+(fIsZ|jv"
    b"NJKg80&Ki{%tx19m?uXaR6s8QM^u62K|};>!||pf0-{4o>IC?tGsxPK2gU+faRzcKQ>+24j*LAhqjlyV{c4aA2cU9KDm_lpH(!Pn"
    b"OthnEoUTodrXZ@I$Nh$bUp^YkXtTqKKX(msJVe?uq4=cs3aA<~322R?Xwl~)Y%IFaa@g0UZ`d6B)sTLJp>JSJSyaG0YccIZ3ihkQ"
    b"!BP&3_yl&0YGmc8jWH3z&%D{%%TmNw16GIooruB-#4Pyu3%>z=hm?g8J)8Qo39*}5BtR=szW;!`jrUe4gNNX@wEPd6w1Ag@9SL<W"
    b"VtPdGDG;kX$H2^XQj<OBIPj{~vT^Lw+`uXPpn_?tO(<NCMaXFcgiYx0d=Be7os{UaAJ_pBURe|d65{UywAjJKOWfCDiGrPD(2lZf"
    b"YgdcpQC{9J#FWLd5E0+xhvn&nSS4)Le3Wu){5+b9bl%bCioQ(Y6uL{;h9lJQdF~Y8GftzgGfY0_IwTgqphn4wq+kU^IXcW|&oTK6"
    b">JeigD5|QPkY1qJ3aQ-(twc;l5Di5%Xa^&mlYhE9Um0T;<Y>;;i>%EqSvg=5K1~(HK2l3J5KaOhl3=djFEC>I#pqrC{4H>_0q6V$"
    b"UW}~0U?+;G_Dff0K_eS7kpviniO5)3Af%T8)&(Vg;wy7NMJ!2&6!1SNG%GP$Wg+HWM8hDZP?=7FUSVdBF@8EoLU7p9tx>4hbGFzv"
    b"p$;-@dPz}GoF(TmC^H|JcCSP!P1J>f0tT?gZjb<1(CerGd0h#X(~Tq{@!JRzKLaoVaMnA&vfd6Zt}f9>_nI>%oA2pzAGRmPEQhMs"
    b"3O{=C<LTuIa;9VkV9gdJn0J9;!oL?&dOU2Nz55IPsLLPKmiTdqe>Kh3Ir5AoE=s^cdK925CA5?;>D~DDa(s!QWoE;LjTN33<3(UO"
    b"m`nj+Ic1|&sjA=ml|$9RM6<%yhuXx;CT^|PYyy76_qW>j+r)Pr&Ks@VI0MeWxCQQsTM@sqz`Rw(Zj;5h75RC*4$2Wo>kF+z4nAAz"
    b"xpn~m)ehqGc^ciw>$mfAF^^ge{4>M@Eg(cUVeVm5@0|_5!Kd@y5dXX#^}G1@{n5}Y-iRg&<`6nC!|mrUmgOWyH4Z8ZJP8&vLV1&a"
    b"!do4wjz{kaZf{8NFNc?Ad;nck-x)QERSEl<U}yulm?u_Vb!l;jmyb|H{zzgQ6n<Bh9kl7D)x3-PTSqrnwB^vp3$#0Ptlc>>{|3@_"
    b"iR$=UZlPLP?Ujn$J$3Qpf+CE>dPQKCK6VSvcUn5&QsKO?;AIYSyyr@HnAjYSKib9Ag{62z&)gb1pT?Tny*xcNE(3S>$hSknss)NV"
    b";sGyGvTNW85LJPv+&VZr$43U%dV`5zO?%>4<nZx`Pw%|jJN$bF!X+c%sZSrSX3GF%4tR(Iqo^towCUp3&H#r%w1vB%91)pIS8G%j"
    b"d$ogug(QpS;@-lSgpY7c!JMuLB&-4BA^xhXUk&xEseZMd61}b;G!}b}N+s3`zTDVK91d(BZ?C!E@^m=(G8>LD_QzR0ruPX-!4>W$"
    b"v8Y+{=UX-fFdFSTJ~pd045dIwe9%xoYZdtuSXcU)hF{m<*HiGTt@h#X*WTzG)z<P!wMCxYgST(g?{AOBM?s@OWbpWXKLLb_ygMG?"
    b"6~!$Ph{?TY-A#gA5+p0VA0#S01j$MoU2$v@L^Baoexx%noT;G*Na}b_QNmdnnL4_%6;<I;?9gVq?A`M?@Gx~#P!`4cjUYIQg9U2<"
    b"qj={}WVh7A*=n}*7BavZoiD2~MRy^;fD{<K1s6c%&v(EQ{sluIQ8427z$pSW`u*+|9T-P+pOXR1o>Ar;WFG}gev>=*M9L_OOKRfD"
    b"n$8fGb|BBmUvlPm-v$^i6o2zEcKQA+u?TM{`=9~yczd^;)5MPHmBp_zmZPU?IsVKKv?}WP4M+(e_{WO35Z*u1ygb`;=8t$OY}6PN"
    b"C-tq1Cn^5=`VQ@iv?+)syh+Z&$!az;U^4-eu_9_kQQ?<Q>vjMi+V6l$Gby_R0$p2MgIak%{Pz6F7(ZkF8P(E5Xhm=GPW@vJXTgCR"
    b"-ec??jBHKstOw6gr++l&?rP%sxZhBcNRIg!#KllB5+)}$AnlLVg<6s_4<GG?f&RdIa$%`j2(Q--{LG*Gicp~vZrw2PpvJ>gvWqqj"
    b"LT4EpI#F?#xC_EeqH-}jCXIJE(b~gBpzTUGlu7!1bZopil@|s?!kvkwJqjT8kog??Q-?nZ)BtidanUyiB$35R%+u1h)RSaQ*~OMN"
    b"8gxs8(nYZXP2oc^LY6F$3yzmkS|efAgeXOJY$C0=z6Z`h`gw~IQ1^{dAag5sR!q*?nFqk&^dO#if#JECu;6}OK@a4~azq-#VC>rg"
    b"&F=tk$z?{H>|IhgfN6Q>K&xH87Z5YieP30rb>G+3?;&O=nu(}}2^4v2-{0HDgBPyID8#(QXMz98k{}931!o|d%|co7rnqynvvb@#"
    b">0X_VtfPzblm1(@6(j(feAvd~k(Aa(Hz6T$wT&u@BtpKDPh;(gfeFb8s<t8lNj!~XPceZ<2cdXv?vBnaw~bbU6^1tlF+LX{2{;;S"
    b"iZ3HpP(2aLrk;rLimFSVhQCKg4?oB0e%p|p*EVrm<xydB!xeFpMvX|c<DoLH;P0KElvTnzIMUAC`KrCyYJh^xu+fOPn~$$~!eD^Z"
    b"z?p%GoK+B#HaQV72J@6z+Q-ON%6|;g_N#mmQn<aY+=!Hlq*S8pshU>fMtQVyk7Cxd*D<|U0XE$IH6|s%9}EtEB_Li$&~Bjgjb>{L"
    b"xP<E7RA*rTDl!BPCT(#8Z?E;)c|mtv_`0YyaPL1zySef6b`8X*yr4h6LLhoeQA4D-l2KQ1GNQJC@hai{18Jn-z`%yFh$=9bJz;E-"
    b"@ljNc%cLd|KwQs7H}C-{iZGg`P{gEG<K@EQ^VmnBCKI;MXs$glwFokNFeH~F6CpC)X4u8;tlK{)1OSqk!ULYm8<~QP?)zBLMyMmE"
    b"LSaT~3i1#Ov6=wEGT}YGG_d5Ap*4vHit7I0R}3>_-)VzN7nPfOZJ~_)9aBi6t~_fd)xe9NIFo4Pf;+duv8#pj(9UjMsY9ts?Iy8P"
    b"><L9Kt)|wgVA9N++NxkY*NkP+)&)JGHZDuH%Vj<hO;2=k8M8(nGhvN|5{kTmdF&bVW&0fy_Zhb~uH6T3K8Y*2vq%cGj|Dd_Z@hI8"
    b";$R~&(xDTziNls)ID}Y?Y7)6xW9y;o>oE#66wd^G@68KX?%sYP9lvae>S36dq>Vd|<{Czlj_sBi>4})${{Uw?TO0(KGk3ALFYvE9"
    b"4B469mN@#LJBe%|&n}L8r@Lefi7c%ld2jR`ni!+raAaI|M?m$@OU4{;4A8h~7Fi>3WIkyX`3S2)S&vWvsx@?LGtn~MJws2}-jF#a"
    b"GAyd4IFGS;+4^n{pb*k`^IEg{-P|PPK%d-4ShYL&uP#mYh!aB#0SP>k2?Qpho1tDH(%)dfA2G2~OOq%lv^6rrX80lYU1}r5cjEK)"
    b"0*di33Ud`?@AU!^!_Otgc0d7;3bh7_lKc+_E7V@_Gcc*OdWHU>XPWtD$!IhacFRzdYQcZi2vi-5(jz{#nyR4&ClahlpEhC4pi-+Q"
    b"SK$7E{5<ac;Q7IGAGLefg&!)s4ez`uU11BfH1_t4`i_k0_#DM+)m_!`(^K^6v6ymVRm-1>wnPY3G640**n61Q>nCiqQMpN#13;YB"
    b"^cj<y9<m`p;R!PUR5*AI=0Y`OM+<eBpXy;MYGk@uz}=GiC#zY^Ou(%+ICzZke13vgwOVZ>{2E_5X^|fj4Lot^2#mQ?!}L;W3<uDu"
    b"YW*;02=QhP2zOfePa|s-Fk@mA^|~0vp&CWC($4E#;c0L05O(%6{~;XN+iMkH)VAqWi<EZw&p{=#c(#{q8c-Ex5Tk@vYt3|^7Y)NQ"
    b"LUAGP*Xm6g3?PgcLlF_}00%}tC{P+R(y9Dk&<{*%k0^@A&D!>B>o6Qz$Kak#+E~@Y611(JYqdITY<O$z8c)Sox#CVH(!9V8K>^JO"
    b"VO{{1<?ONK5NeIeHi2!Tepg8=2qdVL*%vql1a2L+qJ5d{U4tGs?#BXBJ;MCjeuf)0`kL1pux<q=S4iU!daae!Gbk=_Jba=QTGYM6"
    b"iXtSN_iv$w9jYEM+2$>QXoIaD0Eh--4Nz>HAVkq>_AJ2`P#aE!{i?TQM-Cbr`_bCR&5b!^59%rZYC6TzAf`527Gdp*xY-11R6i(Q"
    b"Q~8?=M1O@N2GrX%0>nZA01-5UI^Jr<Z#NeoYsJUwi<6lvp1bKWp$3TQHY~#-K;eR!n-*D1qU`~cql(;CF=HrN>Dx`E$9n1Uy3&Y*"
    b"$lKs@KWE1ZRExwjQ)pqnKZIUwmK4u}(^ah&*X+_DIiWm`#H;b9X-9S`-ACunp3hyh@}#Yu`tC39$d;~pP?JE29P{P?wAJ6%1fgvl"
    b"WbG5#6y}a>(<<V~xPctRir1>PX*F*@tyZngT*$gw_Yc>=Fx`~Ik5|>`XN^KY@M6TXA_0d5XkXvif_)a&WUQThgFXva{lfA?dGw*!"
    b"{&df#RP^}e%q^%Saew>kKS{^w12R|ClUU(Lkz*4BPjNUDGbs?c{=K^lo(m?B>dMn$vyv<UNQ|-yoFB-Z9PC#z1-Vt=7RI-o<L=<A"
    b"#CN`SLhs^&`SQf4TMoRix%FM+s!zrmDcNwbf`v%<vTOMu3dss&?bcDc;N+}H(I_)sJ(?P;Xu&z(BQNQYcx(SJ?wtL|;<4xC{AWh9"
    b"S1zmULAa&_%kmi|FdP8pa?6LIO0Y$4W|_#$f9wM5?^>7_H(Mx1_e?iKDqaE=z^V9Q<*wZFpYh-1WLPu**1GdTw2DQ;yqn}_J6y7j"
    b"cXlU*e>*E*GQJ~t7zhAy(WE$g@vQO6n@z0Sm6z<^80OfrXS0I&`YZSO61~B{G(`j#i}Wjiu^sbOaywwKJ>T)6-q&Xqi1xiv&-%K5"
    b"ethw@tUYmo-uur<wcHdHoGlsi*jlXa7nY4zHJJsgQAu<WPR=c6d?Kv2@KVd3r6!+m0j>Lt-C)6CG@+Uk*H3;#w+^#^esVzuae~aS"
    b"zl3w=VKN0yGyCxu;|t^R=#AlE4oahKyz!RP)%=Ml(H9g*3BN$GwsCoNdI@`&9lBqgnd_Q-bI~0fTbF|i^cd*82#u4k^(TPak$&O5"
    b"_x<DE`BAS!Di#VC2rWC$&dd!l%@k$fn^FEJe?DJ@Xs2I@!7pjhi&?$;x;r?>UU8Bok?e|dT_FO&*l?id7w1Orn~y&qU5&bLPJ6-_"
    b"oc(jYkWNP!5zy$Jo=B2B^I&f5m7>{eXGPQz5v|%l^N$Uc;{_H-<$$^DUqr#RIe>-;09Z2mwIf3$tJy<c1g5_+F#U}P2UuC#1*lyS"
    b"DK+r&cQyB5@6!<5hR9XX!GNYEWAtvgUvJjosRmD%M`zW87Jh5k&<9HLfDaB#4PLVkFZ;%Dv|j<XK3t9IUVBY1)GhbSckCJF`V+oL"
    b"E7y288eI+nDy_@|uKv`M=^F<}CF6Vh-u6Ovz>axtWi-=-Q6Z-LXy&+t;!7MZ06%HLm$SpKjE71Y<UA0FzVdu{e~*Rn#{Ax%|FE*r"
    b"d0{;B`Io83jvz&`&``5G0vh^1Ek!gT<nO1qoi~I2+jpaq@#x|OYR8;o0yez5e);kPjQ=)FUnByHaZ0dts2v6kCo{jjHpjOZf&`kF"
    b"-sZ=&nZhyMi5=3|IoX|})(vfB<JEHM&yzz#hNT3nG@Id70(IrGdk*{cjW*EC(Y#@J@!<$?9D%hH13SLmI4*+^daQz)V1QtLUT-y9"
    b"EebtE-|#?`-yZKa#9<2DndeSBXla3L&3Mv*<zr=W$3)Na+Pd25S;o~j$9Qp%4juO7se|GJ{CMsh#;01IY6<?4eQ42N<U{!cRe<s?"
    b"B*~g_!SVvHcc$KK)-lm!iJGi6M3V(n*c@tvk!D{9&QLPIQ%Q!7z7ri2jfKn<hd}r$)>NK0Xx&{e8FB}R>0nqkaML)oj~hU}>7E}M"
    b"6bqwwY5*hruLhk}Z~CK?tMhN@i~@F9IcQ5B`U&UYFnh($u13A%ExNOS$;_D|z_oGBtsTgTMm+#c^nSd$K5uM5p-rsX<xo&;3KI{Y"
    b"KVNlE`zQU6KO1M=(Z`<${objWY!!CL#h`oswwE!)G%_Bl(Td>;45V)OK5V>fM5FC3hbVEWs->$EmDeL*tC-^Ch#ZK@(6|5R|M+kJ"
    b"*)WdYUG#_jfm%z+g~7`B=zM|aL@|YlqBYj26gM{YxBvY=YuM5|H%|L+&y!8Df92Y?4mLN12{9?Il2JJA9gVIAy<(yr$>ML_5;2PU"
    b"QmNMDY9-391AJJ_60R)Ao<G<jH*!S33-kfb3~#c$>(r{~;7^Acs;?B9Y?;F64r<P@_VNz6;W-B6tE}lq?f~kgShN_eB8N#zLlP-7"
    b"ePF$?b{%gd_&>tj0T6}l(-0-}EvqGB4D8V6xYnwpuaB6l%pNkTL|Glg@yN4mUS53N8yFWSClXth{_X9|Whvnkx=0kG)vVVWHFHfj"
    b"HqrL!Ba>v+T|uA~o_DW~uFmyci)UYq$Zpr^hz4WuN_!zfuhnanoF1jAt3Zxc&Y7aRe9}L9*M~_yde<Gi{rEG~I}lwi<^pYML=*Vi"
    b"Ely@Al}#C2@>p)IAtX>6O`(B76*{1Q6+CK!h}<83u*lb&v>M`|s2wz_%|mlNxvV9d#=!n==4x|i=rI2H^QhN9ABlAyXh&%-uuUk2"
    b"ikbXY#j%g_nUJ2^B&Z#K{Q0aq7|`;;Cg$@n4|3i_RFlYs_uOkb(_Og1$NvjeR3V$Qk|}^LT5xX|nesqq@dZ)TNYB2V`{B}a!Yz<Y"
    b"E4=~PV72!1kWGVv6sUVO>;YRf=v~5$_Y!mn=X7DOFyYG9xOT8@!$XRNF9QQF-32FI!$yDq<|rhi-XJI7{yVmKHhA9y`Iw{B$yO=X"
    b"`LlH&Jh=7R@84$co6C#A$QTW}QIqZyx~S7qQlQ-5((1$=uWmE9Ok#15I+#ZiLzP!5VpCW2n1Esa*3sHn$5XGFg*Ss<_bZSc6mGdZ"
    b"{751E33Jd)&Vd$u^FcDx!zJb)dT$48tkp5i{7RJRnXC2iXT0+$8vs}j;}mu>+Do3V%zIQNE>-Mmy;d`0>Ij&2H&|-ovk>3c_wbYO"
    b"B2^g`wFUF_fb;@ilJz3R@uD!??Yw0v6gArDxI&A)i7awKog$8Xawr4LM|}gwjYvqziBaGP^`;nRS~6;8NJdyUW41PQB_+iy{e|8G"
    b"gp$SUL$M6v|D4U{D{g23+v4NTM{sT$=e-N#E&L~ZH4t?&#rDlA0D{`>4bigA`1rr!m73V=jdtB=HRvU~Qy=E@TnXSD;9nO>)J&LT"
    b";Z?>+-$H$;5Ko|$jhttOID+zxd>hj*H7d=+mYdnPxE6sCCBDMNb(bO<AR(o2$Q(omIKL&_`D1qDq7Le+?KvFLSPxCq8lpa91=4{^"
    b"75Nh-uB-)zREKO$4wQC6U<ocS@jbk-e3}`@JvM^mm#El2z9O!zfBwEdLN;yZ6C?o9=Sgk4PmvadR^tec34dmX%(6?Z#<r8vXf?#N"
    b"Aa1C6Ijq)d)pheCBBeSu-GF8;n3}ByCQRn}(j>WGCs``NG(I)ysmR&myh}_xQa=9T#x>y5d=(e-3y@U;@1D}m;s9~+{OQzlJa;yO"
    b"dLE~NnLl{TkH3_SQDA%GRs?TQ_Q-#+O>qr>SlKhu)|Yd}tT^?OffnAt_$cD234O3eDb1XuX$NRpn9juxXDyGqlQ9E0$hJ{GXb?$i"
    b"HGpC+fqCE4sT69BrviJ;ZP&}JHp~0<hVkLuUjSP3u-vK`@Uy_tjEngkjo#z54l*k1P26qHph!C>DPdi=eL*l;k}dB5Jv)*ri2<1x"
    b"_AN$o=BT-u7#31iax=Z#VK(qm=-tPE8uiwlDCzZ0p28F%K05EILBZG5TD5)F*4Ii(g&(fwAIPgi2zYX4DlwSx^D=pb<V-A^TV)+B"
    b"ypWqZa|2fEnz}#MxlM>P#lrhQ<HqQ78PkEV2C0$Nw+%{kEHnNO-2d@*mjD8}&^u=+ZfGTTU0fMw7sns}>nR~ub!+6RWpSz$oqFbl"
    b"g4;WVUt|ACG%uJ5#Z6bM)k$p<<EFPF7VK~mV<>91)_(JlB@+0iUs!!UrT=YtaAYY}<t0}9W@{^O8Tf&Q?tHBlE}t<<I}rPA6PvKG"
    b"$z#Nr=vm}MEx~%0J-3#SEsp&a$Vj_<;ka9k>_DjGguXhnv>8SU&})GNL+bUH2|!sO;yC-a|MI^WfBP^0&6wK{-t7uR7ICl`@+|gO"
    b"4}ph~=_srmaf=ClIE}nyGFsfw?*9z!{;%kp567_9?#G{<J9~kbvKVhzzP&W=@v2)so;1Z>xq8vUEAn-H)6Oci<FSDo+I*L!B&LX2"
    b"ueNmhEFf*T)kLQP{SqKnE&u!?b0*i09V@bGmUJb{=ZaXZJoZae#LFPyk<YuQ#_`|&`p;eX@$GOe;aVeS3GIdkyGQ#A)_R846t@W-"
    b"54>5U*+`08P?{W0K4EUC{3mT&1PG_Ytt$xb2zh4-DMM*te(p@%s=FOE%+YL=GOze|eho1^EGn!$WUdu9f=@9MNa@`%CtgT7CE^nc"
    b"QiLzBl!x?tYzNx7r7c8aj>_aElmTf=hAshZd!<A^jL1^-nY$vp9`!ABm-+RV_N^7ckj6T(^UpqX_9s(wYZ$`7OM{VlA&?KCHyB(D"
    b";t&QYu06l{#aHpVqh43rCR5D6v5nq}3vSlrXWVr&&0zo-%cNYZ?RKw@1t~v6YbRi&#N)~7$Nzft4y2+zqjx?UeEb>p{U3imde^<&"
    b"EVzA|N=Wty6AHcW4Tk-T^R@SFnt2SGa`8lwR{;k348tfz0ec~0c)<=DYrAMBSDyQim_lqBO!2W`zIfMuan^n@)O&}fzvlIiRQIPF"
    b"<N8Me55ImC4gB=o+{`zEm1*U|R3PwFQFNC?<Gu`s>V#Qs>fQBj9V^~!u?q#+5w>OdILovV!-EpB64R=Y7H{r~<f4Yk?H#K>ai6IA"
    b"Zq)$<;Bfk8*(}Cf<#93;q%VzTGi&%7SWHz1$26cUMMm3imMd!p5xOpqpt$|aXaqTt_Q;Z!XO{bf=AE80e1m5U>?J&)O9ow(V9BJ{"
    b"G8r5y@&U)OfMdM9Lbb?`0#MnqFaoh<{RHm_=1(zu!jvU&!Xk{~Xkh{<pe)J@UK+%c3kT4vHI@{pve70cW-uWR0cv7<T~%cEP^~u)"
    b"8;+UXEoBw4&I%#wSxk3!o(J<&b!#lU9ki;=T5dP9jV1Jp>|`(LMtpby;_0Y&j+8AAcKqsmn;rw-L(7p$Fr!0{?<>4Gq26LNh<6u*"
    b"s8>5N4@r47UcR$uOA9!=(4Vh?^yc*9&sQLG(*>SPovC0foNVCI6+<NtO*ln#FxJ_<Z?0(=Z}=~a;kW0bcQAGRKVS9CU)>g(Ni6JO"
    b"=>dUU(<Itk2vgw8?qJmKouZN05peIrU*C3!DdaF|=bDBoVPf}a)IW((2&XqITbIBos?t-25Z$*Mre{s-z0;GucfD^Yj@Y{K#>eI%"
    b"iR%qVmWspwRsZ~WxUQXZgNzHzHGwK(6=H@Sz@p%D_iFSGm=>~;H1q5|k~<Z-o|p*<dU&a((vB5V3`r|Y0k8=ADrv+zvp_n!%AFlz"
    b")+lkJnA$bAnQ*<m57A4`RC`SDX)h+R8*=%UT_Cd48uO+sMGt635vFO5iF5itjSMZIPl6^~w_D8{BZpwn%B6uS>@hO-hzyM+kf506"
    b"3iONq#1g^`ku(UW+}b`#b-P+DVYk9dg)}EG49->*N+-XaxT8{rCt5~{Mc_Vo{z_yM%yi+(U>38AbyBf-(EVM2&rehy8!N&1B4hlS"
    b"AJAJZ-D=u0FS+}YHiEE>iA#}u&-YjlO6iW4GP)=y;S;;541+I$+8llS`M5`hZpzxan7P!Q?fe_F98}mpWeS9p6J(I~4fi_*p(TR#"
    b"MdS>+2tNMeeEemC7jHm)mi8)$xxb|6Phxhqqu_cB$ws-tuUL*^YKQ5urg+n4hn4y*`z(&;Kbmy=2{NK%w%O#uWJ27g+bbNLn)niR"
    b"PWTd3Yvxb+fO)Slp;%KYd*iIfMrMD+fmP7ipd#&{T%6QA-T(;da}kkZx4&%=ZvdHAgl3%C`{OTk**me}n3-XM$2mHEb%zoD(S*o*"
    b";VkN{TPi1#h$M0z{{GI7QKY>ryVxYj|Ln8RPJMe~VCp%MQHR*RH=Kt9WkW^+%*gS0=g-9Gh3B9O<CMz7A~+a0%PHv+_Tr&>C|S?K"
    b"hICWnkG7>rm^2C(LrS+(GTx)$D1JxTw<*mFlx^oAgOpA=#w*PT`Mv=gvkJ+zlXw8&Q~*e^xH+Dg=G_hd<~mQ~`5dLUUhgCwW6?j="
    b"<NDv*pZYgBqUY}T3~O&GhGZW@(F&9PkpQ%fI(jTRp>aR}+@;LSBvLMgaHf!@t5JEXRw@VC?xNCTR{F&rU7TH>_K;nKTIh&cF2j%J"
    b"$;pWb=?hSWOEJ3G+AG*Ob0#*F@Y4BV<%Mf~HKoYUDKP{0dw<238kqh=TA!dFZV-I@w<RWZ1q!eNu@rmMIBd1de-G#C%#d~&W{YWp"
    b"GjuUa7i?3&4P?`H^?cZuM_<6I+4B#EGjlPfnYWA)nZSOOO2WADCxt~Lg{QYDq?83vt(|>tZjOYIvr0rf#2V1KvRW(x?>@$f<OO?7"
    b"kxHRAg>Isz6fj>Tc!U?wEFB}U+>w<hGb3gZCnk$XW5Ha(^PT%7)5Dhxw|ra9z!Ne%6Dj0b=Ls#N)m$oWj8eT2O$)X8vjl*G_`6jH"
    b"0c&Yn%)Hw<V70&E<dn+$SRBukP9Bh)?THMLLe5Mb5E1BYPlDJw{^oNa7oFs!l!|M&zTTPc`|kP3h;I%}^CV|^{f<mJD`d!gNo5-1"
    b"UdG8pNu9URbfjq~J5scP7&@!DZbQe$X69NJX)8rtHoYc?by`k#aR3Z+@L~fI%YLv)e1JV0y5?pkEq0jcn?Sr>v#Qt?#HWHOJxTJF"
    b"0zxBTyh`gvO=IC?YaX|t_YsMXIg|W<gbrxN#5rFBJeTd+Y<158B{byt)J2K!$WKI@h#o-aFmquTiZ~!~M9R|<t&=`e)IO%8!UZW5"
    b"v%klQ1NKbpn|4GCVv4cO3(DSESfc?;kTXFzBOW@FaITpwIX55wMe9>r>gHk{i4)VmqwJG#VA@X6^&2pn$%{_lgeG|pIZ-%Kgw5A{"
    b"6ILf~P1;+_mKonL!Drx7l1{+rdvS<{z*IV{rVm^a3^9E$Mn#$!f9fB7LQm40k6T2J`j)Z{W2%tg-kW>qz+=$)GXW&oz*#AGG=pn@"
    b"`~@&)&ed}-UozOWb*Qxoy*8s*(sk_bj$`DwCUFep0E*zFk;@H-Sd_w;eoj0LGE>H=SM~!?F!@<TC+V=Jp2AObBFicoDTfG>u`P1$"
    b"@I?L|5a)pZL2E~|{C!A4-mxXT2M#;e1#?6I|1`XyA-?1?#hVoWF1y!WH^da3<*RKKZX6JWk`l3Uoj<13Gx+k_9AlU}D@u;s(akn8"
    b"Yly@K93c8ewi#RfSUu8!L@Amn6)k&D;2e}EtNTS*VBqMchRRN~?uOX}IoYy9$Mb{*DaO734rdnn>`%P;ZO2?Kr@IGco(RJ-@<^?v"
    b"I~QS)&>)kKxOjr>4H}rOwJwZD)Mg&19i_X_y+OCzTz^=5znR`q!V9&n6KEl6$JIlmiy)}(%qX0+itD#pTDs#*$UGLDEDNL^AE;`q"
    b"6l+kqkeQtKK7pX=ZfA*P!eD3YKjEH!cEh=ksfm{EDv+vE+>1e;wX)d<E&}*47(e%*)2WnU+(x0huwgoOYvoE27G|;XLgVuJvTyt+"
    b"-8M*vbmYQ;!VRy&r2%KKfdoqgu;RROh|wQ^LF*xmCsm^C-*9r`4X@!~!Z`Mw$r2&sbDf+x%j0pF>-cfZn1-ULxLObyjAzC}DAx$i"
    b"o8`xUg>f5DY6km4zkXmu&~N}l>UXwNX(kvLikDZA85htEv~5^(*Qd<yVnhyg*DYWxB{94XjX5>wVp{)8@nVwuC-*SGL?COAf}=a%"
    b"3q4}h6Z-I#5kHpbCTHvi_7Vm8Pj>x^9TO*dQ+!g4y;y#=PyQd7vXa)35t4$(VXT@0Oy+{AK~Wq^p7R@<5<3u>LcpzpHZ7tBnBm{p"
    b"!kJW<;MAiD!z&Ej=1pPuxkmZUeUis7v<6SVv9%FitYTC`5kxU$z%P?WclNO@P5kVMQZz>=VG4nz!a75f*j+AxHqok45Ijsrj$nby"
    b"l$IPY9bXs|-{pHYL5Rr!qI(uoEUx9(3MQ@)CNW#AaP~^^gQmDq86jj{j+iJrme?XfB{4zrITv>9JS-UCuVn6W_j6o8<-L8z&8jw$"
    b"3gWp43<r#91>GsAyTD>%L&vsjVrTV_^nLUR==1A2KQx7nb66?+05WJJwW@`&0F5t=v+g(6$=BAKZ%4ghp6)V|lM58t3QsXR4C&T-"
    b"=G_AmXB-%3o}XAR85VW{=K`QTXCz4!nNNM4RYi*@#Qic!XBP28o;#tfK;SaiyX5r`@>PrIC|XxTT?bjg!yO>N%o~^aooEfo#>Be?"
    b"g0fLJ-n%^dvlueY5u!7)mML`lLfpu7%vU)2Ym*x^Z;BiC6ErZawg@;deT%?dfe;ECXR!j77F(~jC}iti<d+-s$_>++<3hBuB||Z}"
    b"U%Ahp#^T~0lH=BR+*cVKZh`{xF)Q&EZM>H@hTf*@ay{8w64yV)FvbD7-<z;e+4}vVO8&ZiB2R3g=06d^cEi<zqSyj+`0-yh?3soA"
    b"j5CDSr>ZZxyN59o$|i7E0LjN*i~uiYnv@~}&>uSLb%d5%4))ZQgw3!inENdt0c8jUrt%lyCRz1Kj^pmqh@Q+emE!JSw_B7*ZA{tk"
    b"zI&=vzk8~-OjOOvfp?6PudB711&C+yuF8n%kCeS6DUINBEaWw@CaN+x-h!O8T%{${zTjGD=c9oYF?y{Km`=CDJ$if9w?_T5-oP3j"
    b"bx(W6^_ETQ8eCb6t}jmmnfe=mYV=ScQ~vPsbjsV^Ueg(QblM#b`*>Cg_Y=Iz?!W1M!xz|bx0pN;ohsX_Nfi9IY+MHZZD8NSSx;f3"
    b"QL4i*1SNHqjmoj|TJ2cg-4g~?yqL?|YZv*CSiFNX^43HZ;@m)eS=lURrJWHN+YlHF2>D&bOe3RJ!gcHDSV(8vdgM#k8zD=v!LV;j"
    b"?C5NX8=qk1ww-;}W`x4C1kp#Hk`wpAb6oT0m1*p$mz*0}e#*0p$~3-1_(y{y1Kah3dpwt!2jpbEsBnEMp$V?<EZt>jz9{HTlE5p{"
    b"`refEFL+$QS-!3Z!a6I?Fj6>jffvX(Xu+rvAMqp?Snrl1DHM$}R4n(cFq4GIG-76uM+>CQPeDwiUnroiBcQ(tk2a8|zZY#>PxDZd"
    b"$Lk*{PG1@3ZuCA}O{d<Ih}XRp4V=bhf8$32^qFYjvzwoG#Ty0<FYwB4fU?W(^5efPF=eA<BqV-^<~H<D7z=5g&ty(BD^Ep$eZpkX"
    b"LD37^71&MQOc-;9Z)7^gk81jVGBcAk>HV<CTF(NE$>K}0P7^U8#|PRTE_}dJWWoOS*MDYCU5R#d;=mr7!lC2No%GE@zKwD=x86tg"
    b"|2CkDOLdarwwA_G4t)~(N!s6R0L&U`GJ|s5<x*&u%*_NvCO8l|4Hkiq_x_qL6p4i}ErFH`V{eIB0PK5SvA_NNFO=B;wq<eMN<?V>"
    b"2XbAh*350^1hcw?Xwic9r5L6F7(*{aqqGUEh`k6t{`b&$AjNar;EXe&A#bILbDVfnULjzHd5$vnUj`Y}7<<|>(!Pic{Yf{Jk!a~x"
    b"P%J@4kpUsRN8*L<;TAMOhsHLiZNjc{J;fEuncqMYKb64#F0@l>?9k~*Kjr~zA3!#nJFZ3ksh@VL8w##4ca+wS9bxULq;GY)Dlwds"
    b"a$4IEJZ00NI*WVPnc1{;^M?YwOLG5fk+yJqMwDW!!~DCa{VD8Ov;F&>xk-%-p)owvYoE#sp!V?pZ)nNNYKfF2Y~=fZWS-m%LD=e*"
    b"NCM^?#>$g86Dc6(XE$vSS$+b1kVm<Dixe)zQ&Rrkis&QF)-RT#+ww?76diwrtXjev&Cy{Sf1GSR2fCgwWriMTpH3hITtbylNn8Q="
    b"tB9p7lYQoc>qKgLY13<Nq2kMSrr2QR{VObB*V=<@v<J_pQr(${3(TCqJP#co^+d2bd=8QhMVxwWR)V2VwE4&}Y0k6O{k@$J6i17k"
    b"j@TaCo17-^M>tDE#tr$cyVRX7ML~-%2cRFMSB(61<KN4VxEC$=$qSc29J4fz@$x{Fm+O69xS$Ai<1gqS;BN1%0ZduY@kauV%p7>6"
    b"(k03BgZJ?frYrOu;GuRyH}GOizkm>>3Tzxyo*IYEbP<^=uz?A(>xY$8fi=kjWj_NOV7Ss0J~K857o~{&Y!Wo&L1>9NFj&+!!QGxZ"
    b"n93nacas+=OEvk{TfSS3quC=?Qfi(`Mjz0?L9;-5kC!%rxeRqbJU1+F$TYLLx5;oWvvE8Qo$PTGMN13hye6#NCuTd!i27EIA{|xh"
    b"Yv65&@HQK76^L2StqfJ-!Ae-Aiuv8nyJr}KhSU>MY~x#Ty|(HMQpSQF<)3`Db3$}0#UrYgW9EzHtkgYnW#R$4sR0$+hgM6Z!_Xp}"
    b"HX2#cr{W<|H=>R<VYYA(*Fp?wcoW~CqHJcAp*ULVp%U4?l-%A^bdiRPF`pQJVB7Gy#+lsQIUa05__x3QpP6SD8-ti40UWYW?$Wu7"
    b"Zg#|ncvmL=;~ZJhWM5#eLKkE70uo>XFNp_*OpgvOopGpZBO1o6q%;GN4BjlmN=MvJLwC?qhZ~HA%h9@{EF%X!GT8&3%DF4hJ=OX?"
    b"p8NOgPqJG20m{?c^-TvcN?y^t68faIix=1aq+s0J^A*t6iHqUE=(PV4NAuG<Jdi7EMy5gXl{_NV<snT?PKZ2#=E!R~OS}OM(Y64u"
    b"-a<?UCz1Kr<yeS->thb0do7IUD7#&Xg`e3RI7^I@4uaV@`=g>`{6q7G5nEKdaOH_*eu!<ZWYi-Kt+3>yAACTa$hLO;ls&e*SS<^}"
    b"mdo@p7Q2KF!eyq>eH0>Tt<8NJIwgpuID3L!)QIvO-jM=1FOTR~VTr4-?C_9aEo}7g=D>FBQWl${D2r>7qfCwd@y-KL9Ra2L&Ha=|"
    b"04xM@5FLFu&?jr|Kib|h!}&q6ep~Udsp^2^Bq|Fqx|2O$@n&$iSz11UTd3TF_1vV|i$Y)h_?fW06e`Wn5ExF0?!)&P+wOf<WY3?^"
    b"1|NS3U3>M}PsWc}6!q9Y^2B9ngGCQ%r0raeBx9#Akptlc`xkJVn()Cb7PAz-Vhn5#CCpSyDGS6kvm^}~DN!;v)Zstbb?m9z8T<ZB"
    b"bc)UmGsM_ok$tXNEDB$Ss0a{v5Uhbg?!YnLJlL!pr?rOGgbx<06LKe2*bSqLODP$c2GhfK@O`8|cj0-DykT-7iUD4myhP?rNxqOn"
    b"iQX(6cv#2M%8FB$TDQ_5qHhSSn2TKG2?o=$0l#8l7W(gdgSVK(SPM-}>b&>e)Bf?tpOrC8e8Ft8`_Ji0s+9o-9-Ot6u`V#FsGsVe"
    b"b&pEML-7AL_if8<BTIts{S`QK!Utpvk^o*LN;Vx!QIy0sCCVh_ORF^qkOW0oycr;6$$cC#AF;6!`v)`c`>^llPv%QDGphg;fC5O`"
    b"J~QixZb?8@p(-mYEAMGJOnUO`D!)`}r***<h{b7pY8H~CGTdjxj=%Ht(Y+PB$ub)I`TwwFYBaB3{2$)-c;#`rI(L=Z4djBmjOw^9"
    b"W6$7d)7ZzE&Y=mRB<VmDYo02FY)Y_zreb_FO)mdU37w|$Xxv%M(Q>k<_|D1Xq%OMJxO?h4)CzdFP@zCbG+=x@<Jl-in^DMbf%78M"
    b"@gbPkVpPD=$pMU35mf7i&R@YMZ(`w-@ST1H6;9qCJ?%Q-p0m|d|J>-*e)^qMk7&XI?=;Gsv&YbL<WG_j>Uy|P?rWFy>-)U2SN2|G"
    b"x>&|tL@m#g6{<fh%PQK(1FBh!T}oI=ddyswesmL6e`>afvoqyC|LuSJq2oi_<M9g~i||?U#7d~LVTw`5BhhrDv`J#RqKr&QvDi>Q"
    b"jYa4N>7_}Ks1T0_+H5GfMWGte+XnB^SqWZV%)RAhGR|+Sv}ZrXiGx{^f<#QYsrBIJWt)3LmYXfBJGurtvrp)q5)5KmwwK$)ZzKUC"
    b"nXf>wdB^cwT#@ui%mob-?YFz9GBce#TVjr!W8gF75q|t*Mz5$DGMqQM7_+P?v!y*lZkKHP$SefDMVb(?OSp%zHgE}NTAKn4Kf!1v"
    b"a#LiTg>(b8OTuRw?jQfYv?;&|<MRO5U3)<ATwyKtO)O1PxicGc)5G9W5c#KMY1(A_GZKMjO-*o8%_VJ}-{p3i?Z)y$2YvkpabJaO"
    b"Mk`7$k`5G-6mzNLW$g!=r?;62vw?5-^(;8c!z*rPm{JD=kB15oM;=l@5w`iv0}(NjrhnJ9S!@M0Cz;Y71{n)9$xxcqx|-iWKJu??"
    b"78l^VWWc@5JS{&ouW2?ja)gS-NyymBA2CU8WwG6c9&gSGq}w{TGUsM62I+}gNTraS!y{mcc{SHRqXbn*kBsXJ$(h>h+fTk90X+Cd"
    b"@~tE}q@uQJCmXpT3O5?%k=da+?WCWjP13~tj0;5K(*{uSqoj|0R@6f$J5t3n=5vK!hZHF)BsSvy5>k^srO&6L5&C~c>X1mM7=ItD"
    b"k(4U06Sb;Fj#o-r?37#()Eq=vRI1H*ZV8|B)55DK5-dj_jc!%n&#ue6{t_4Z-T4=sf{X4IxuPy%#io|`0H8ONSFf<O41;pWjw0VW"
    b"p~in#{J&lNJFonW21!98)Q7_O#e(vybbLC6tN<+w`|$@yA=kU5{>SwH9pm6G4|{@H@^Wy$mWqce@GLALocf2ZsFZ&-I$1V1E>6m;"
    b"9a1%ptk1)T`3#DMZD!zZI)fP6MRhNv85u2)Ul|AA6y;Bv?Kd?&ZCf}FIX0wm-zlF{bC@KSB{Bq(iig^Ad7wx>`Bhvh78zvOE$AdC"
    b"zlW9Zs9r9W#G5adbF2mHcSSWps$j#40LDDm{PDz+d>Q@wvi@uu8AD{`XqHY&#VU|~_9i4c>Uw8R+2qt3b7%vq3NT%{@^R8dd5YUX"
    b"7l}o>FprdhZW+x)>JavW1M20nH2i5;^Pm6g|N1xACSVLFK!t&S${g^V;E-@o4!<dXh69qzLk>Tbmz<jo&kS5~)v3b^-_WpVa|dQj"
    b"+JD!`uRC>7jVTPawg(+ZEc3QWV=Nw%Xt&nI&(iwU$O=*X+v;pux5tIT-FF|&{<`j4A4{IcNKtkbp_Iz^&X3|?umUj48aJOW<70(<"
    b"Mp!}7FSLX8-=o}yuZ#^hF2$9DZ5^=<Na=Gwz<bDi{RE6=Q@Yjf(sOAcXfUC)jI9dZZKFEHl6xX3Qc!Ol+NHEk!Lr0&31u@=b}U}="
    b"W;?*k3AU`XimwBtLe(b9jaW9SLqbrhJ}nxd&wa7&+2i~ff5Gg1&9-Tv3$8o|W2it#S8tmO+r<zolgcwk9Sb6FV!O}0NHpI^DBNg&"
    b"9MQbML<SU6*sp3bArcJ(4JhD2&0ul%sKrL<7g2MJu|$?@P5<%lOV_6G9gN)h_lX_WA@F2s&|pF=FcQ;JKiEU{cms{*S*zB)P?}f0"
    b"M(4DNIR?o=I<6w{6`2%WzZm2HQ9rvFKYR2GidUrZ%+&WwtYNfje~}Wer5_Nq9_;7zb3~8!cpWq5sj>8ZhV#Bh2lhT*lTJ~PqQo&Z"
    b"CAWOo!(;HQ`L#FmdD&o?)NuK{aAx<4rG&on$`q4Zv00G+0UpAA-(<LS=aW#}f|UYRv(Llt-t$zPA-x6MI4i5^`5uL;EmGfbm1d?&"
    b"$32jZD=!bQ&DcS1oSOwA>goIo>GWI7bxiH>Qk*_rg5Ta;n+-hBM1j14wXi9Z4xKLiAB}UZ=GX0McKNSldz>xJ6h4p~|GV_mDWHkn"
    b"m~^k)stb(g01(_&bMcqV0m5&f>G>Ta|Du##ETzi=MuBxv&f&jUK?`*Uu7dLubjGlz4gy>4SW^VG+FhU=1{CTxV~%&<7cn70k}dTe"
    b"nPs}-wZI}*AMEc&w;nf-vm&kBzK@sPqhs;gk7*`xyp7q)NRH0=3UkJxeC%3-!Q35E6pIjJ6ejSMe&}ZabCb;2OgTsMpwiqy_)RcT"
    b"EReuue0gTkERq8hA&rZi&L8cZC;%}J3Eq*2NM=`APdeLCx)Z~P{xd1DgfFpXOz*O5q|3_I5S`I;eHn%^8C4-6RpeS2hi(sZ8-<Fq"
    b"<Oj<5AOB}bS1gVC4Ykf238`xjX%tKnYMkGMlap>2C*m2Z2Il^{$>Hp<lI&!w2RbzyIEzRTSO3G2c;$3FOVBj{=sN1F=$K5^$SW_D"
    b"(i*pmOAOufDR9Ui@igy5eyPTc?e^yu*2Mnj5#cNrEOu1I!hOP6>pXpjj<=Xt&*lJR+4!U*4gc#E-@#W+Zy+mv#cyzQB_<Q%CgmyP"
    b"*c|qp`38Szb}aE)4#1=Zb7H?R0|n}GmcU4QIkBm@##jcd#grm4(d89>&x!UBE%Ldf+$l~~2Clh>Hb1h31?$UB37NJnim)$98Fg%V"
    b"p=(RrR_+5A-zDM6mXAIZa}V{$;V|$<Q_|t)XWIk5{(3xL&M6s0j*_WS&k;rGR@Lk4OKAWGIVk&s(9gZE^Z7Jaz;L=`dpbn2y22)}"
    b"`2=q?HcmDEfpkTEsuqslI({8w!2^s{#biYWyUp{f8kS2Et09MSd@2&hM$f5%HIomI27uF>u!vz~6Xn$~6DG>|n2jr?*6TGu$W=}o"
    b"O6x!W?SG>`k)|Y5#H4u0pxP!!1?-5bDElnOCv#7NFTm$&*Vmo)huCxxUHzk)HFx>Yo3CB<U7_Eh6LcE}!O{t^){}O-M~+Eqe(hF_"
    b")aK<m=L$F#IM&O<Z~neFx{6WWJ1mwSF23%UkM<7qi?95hx`QB+0W=$fd9_`*<(Yzp8A#Z?!cy4@r%M#52b1mU@B{~SzxRL^l7IZi"
    b"JUu(Ox%9PgqQW#J_8XJ<4ayvF`|}PkkZUw_GBHt%d_iL6u4X0-=uC1(Mb~vjIE;)Lt>~IGHea5HW&@ghoaxg+M4F(P9S7jgF(mLD"
    b"E-$cL6#!RH(tdU{Nbiy1QjWwhp7>PkdAn=eZQ)@<RUGk%Vt|J7KX^eBzc9&5q+it+L!bz(R?7M`$T^(gt$wG`PvcH=AI(*<z#bRw"
    b"Hp-+NSsWUF$s+1S?tVCI){MW%OLsdSCPFxU(rMJ*T(_~H`teWn-toan!$&H+u#y419!IiB)k`96*oY#=F{$wYgp75rC|mjb&>bd+"
    b"Myp+a(>VR9pa`o*;>w>$$4WUXCZZf2ji9<!xssRr7Ny47psmxla{67TQ)kYqil}$DyT#+X%_DF){-XxMLEqE=z=;O)6G}@krbJRs"
    b";%98lT8dF7igCPgOa=fRGtnITx1V3k=vyrMid>)m6cCM4%cR9+M5gEiKe#mvvrsV6hKIpZ)I=3Z%m-F!q1HM{lXyjDhQSGL)~zs`"
    b"31f#WZrG<BoA|3mC6R@Kk{)GYP+IlV%$SySTNPYh!Jgzw$-AhKPuZvKwR;-~b;%1Pq?B1<h3O@HHk6%H%G^tWL&{|(jyKXeZpMLs"
    b"ixa1ktQ&+#uxU|-Z7TG90-B4ZEY{WMN&hFQ+(WUpTMraT3E!IE6Z41~kY8!QAQSvgPyU`>T1Qp)KFxhM4cr5B?7(Ka&-pE@=Zt7U"
    b"Y%jy;s<?5CbHm(8cgrd{{!S)%;9n4p=A#h{po0EO%4*HV<rTfE%I#ekvV`whQt{C&OV2ZkXNO>;?P0j(Y?$L?VAZ#-nole<JDOcS"
    b")LE_BqV-`RMn9B2m^j77@KV!$%C%}=9ov)1T+mcwl#ZrMo!Q*28U<m2<DttP_mFr#=gNj4zQaqFJ<iVr`;s2f6NCL;#@}h&NUwwA"
    b"Bi0Q={sid*uOZ55U;@8B&#AAQ%_d9?x@d|~(v-r1Mpa(@<Z+tv6*H9&+<}l$PWhXnKaKdmeCFu>*k!#E8H!d`IJiq2iz@}0LnAcK"
    b"hdEM(`b+4d9spl7&ZeZtjck^H9atT~UGl_~Fm)R<fj)C~jZlf*53!7zRX?L<d?03alqW(BG+#UoagY<A-{QY8WdR%qRV-u96+)Qj"
    b"17I3ixmb^6?z*c5+^P&zB1}dRG>bvvr7}VhM)_A!fW)(xgyAT0s3Q60{Db9#LgiCo%m}9tQTslRtEf>2fGp2bhZ#+V4ucg|=^HHl"
    b"<%KbU0-XE|x=YkyQ%!2-frL3OqEL~*YiwJ?C<?6wSNWd;Ek7mj_TajpB`8}$jV(M2Xsm?*GiS!Ik7Y;7#fbH~Lw9=&c$N*6<7nJ#"
    b")}mW92cUl*rQZ=&Z4Z-+WiyVfGP;<^Du?zHh8K8IycjR1=<=q%vXn9KWYvH1gV+r}i2Yw)<6p1#t=EY*g-DwMwo#)a@5qK`-99;k"
    b"e|de?jto3rE*IYM{=S7(h8}Epf6hi{%@TBpmgDDW%HaozdA^lI;tS#VMl3v^L9}ZR(6xsJNh@JOC=qaxn!c_BSg~>^35?-UO=gfe"
    b"2pg$;d;3{=!+sEPdai|Z9C(+TPD`-{I9Lp2I%K#HSzbzJxeWR-EV73z#SLGZ$QYnMUTC-$S3Qjc`o8pcXBzqp-s<djA+)`$HLsM*"
    b"#?_6Q=8QJ=ozQ}@1P?T<uN3y2`X=g^@GCbQ8<9D1JD+RgLTz)h7_qC)h-1@~TTbaln?^mhh3|3qwZtcI%+tnM?WWZ;>+P$v=D7g;"
    b"H}*3bC7G?2dn--IEhh$8u^uBzP8jgEh&VtmA_giDdj9;TQHXJZ0a%F1Z~E%>!5_0?L01Ze(jT)zx%`KSfV>MaOLU6xH+di6UEtBL"
    b"@aWfKynkY1Ov3>iI^@$J7AWYS7g5wV?!wzAc&l7rU$O!FtI>#nC4eM)?I9VM3|5l_a>`>#^Wyt>Y`DPq<<wWiQ0h;*eyHpEQIY))"
    b"{GVYI^CE-C>z;CjbFPp8tzWh@qCC57pEg=%`>OSk@nqQj>9)Wyv>+Z|GOSp@$c?8sOU0YcA8dB9MHU~2ivxIeZ%shrzW=#!;b6hc"
    b"*4dyiHUovPM`U^*Dz-xkI$j<&rrS$^209>9*>{FRd*;JMSbQ8VsPPj4(x;SW1dx-6E`o?Uszykv%^_+6CTJy1Pmu3040H?HeFhAL"
    b"LMlW6Z1P0nmqYC&vbD%%5A8|F(%)P)FRxpTOSI;lssdyv{GNv9;8XAn&R0ui48({;ISlQc_~63t2ymKVt}ghjiCb>n+mR>`pT%1~"
    b"IONiTn{_{#_u;$)4Fz6s`5>kN6R+AO>@X5Tke^)3ea1`o8FSjiKPOBjOx3^&=K?K{Y+hB24i6uPdsf0dGqkxo%&9d|l#aGB{5B_P"
    b"ZHfcj`!dz~hMTlMu^A0#;aPS{pAz&js1JqKd5mMDXh1!&<3hOGae*gWubr@i(T|(=lf5YiT`<*rwOZyqgBOIq@In_3Eh_6MC|PFx"
    b"7s)zMb-Hb|zV!C+M}pz;Pgze1J>XyeOY~~<I|#^wdTF!_*MQMQy$39;)4trr6tcn0i5He&Oah<K`~#OUa0c)i+ii(dKnMm%2%apf"
    b"-yaNy!?adIKr8*pC`fjTOi=jg+u|MU2n}TvhQsuIWnabZLwxG=S_*w?7mtxbDU7fsGBe6o+nuL;k|}ws)j|xo5t#U3##@_XyQ-zZ"
    b"E&*QVD{3xcgjNpL#4-(ih*(PM@TVf6tmL3X!!d3a>c-<0?Lr7*v<R7DSZ*l~1V3(}O&bsQESz18-D5LTFg%r1mmc8wa*m#_3`9OK"
    b"Lr5in=oAJfE)(-?xB)Ix(euf6*lOq{y0)H*M&`0g!LmXg8SspM8HqZ59G22wG35|22nxw;V|Z9Qt%D5YEcRq-r2ZbRhdDn`nr@!W"
    b"G-bXOnr}r<TMs*Z!-JIfWwu^1iMV9F*ed@w{0y!WAn(kuK;l)c{zeqJLGGx}F$Sess4Kya_^<%6X#%nohF3p()YsqJtPM;a8RQ@+"
    b"@5pk_==-s-2d$f?@>JB2gky%iQ~1l!o^<V?{8H(j;2(PKsTeL6bC;kk06V;T1?1=Nx#Fu=hxxz5-X3bXgYv6a1sxt5{GlY(Hol`a"
    b"(9tMkqe3zC4H#@#n{5#1CHsM0AkI`i=IJ;-;&G(;C$EbEv6aPq$Us)BA}5_}AB`br(&z!Z76&o2S122D?vj-+Lej_^;PnGSC+e3#"
    b"aAxck+EnB_n6brFS~Er+#Z5N+O)hHmV5q-TTJM#oQu;O<l5NJ0(M=3q%QoC^Q{Y3Dcw7CyZ{G(Qv3Ea?94HyFdm+b3`QK4d0jn`P"
    b"b&%yx8{J#~b9Z?;YT#CS=qt_W{>YtAiOM5(Br(I^c#+ozx%M9Zvuw{?I#XwMFJZQ?8twB&+w8S_wU&9>?saj}#Y%|~Ir6gAylT+f"
    b"!a*rMicvl+mXue1hgzd+UUWZR)y<3F;VHf?$Gen|_R2@mF7LuF==f$x<al(CV{5@lKEYI!eQK;L7hhE^x#YxIK|>P|PpZEekzRp#"
    b"R;4-IL;-eFBu$FCIDXgw1SViD?P?&<R`leJ!W*Tboff>8O0ptC3YK_AuZ-g|jK*zdS<U?n8-T{65odHpqqH7t1c~H44oWZ$l8#=h"
    b"8#F&U@S7`ZnxjV}u%bp*BSw5*m-K|>-*;vxMItpu2H3T}c<_EkbQ*IP_~%bVCOM{YHcYPO{2_!|lW$OtS@NJ`3fPgt6Gte+02`CO"
    b"j2%|C+u_&gGcq=r(O;Dw@Q_F`G0<f^pA50AG_j1pH)A$sV6f&)&}J+am!6Az-#bkS)1Ts;DZ+Nm=0rpgX}>K_S4^0=Stz*oyf%}^"
    b"gCr2kF`5q0F@op`T$ZCeig7&Q%m06<&I8M~0%#~t8wC=mEBG%QVsx)9UFZJZc2fdH{`{sTLLB%vct^%Jj_v`gC&b4iS{EWufxW?p"
    b"l^;43NeumQ1Z_pDK70>E|M{>KY5X~1Ig82mFsi`ESj88mXb4#4qho)G9DxA01=Ob(%#08yy8e4nAMUGas?v+IA61!B4mzen7gcZ2"
    b"k1OGzB{OTmqrX()uXuChEX?{vtz&lDm$$x>^w-L9`0GyP?k`nly{U-gspeOdWWl|arwS_MLM`GDDRt-kq^oK&*o$iU37|P<x-?O`"
    b"npg|W0AMbbao3N(Ds8|W2R*g0{2*G>ENA8^LNBGmG=sYzl<S_^YS&JKvWA*4&X=(>7?bvbl3cqi!@$&9;Gu)1W6T$7%&Cd}WDizL"
    b"RDt<pkstk@pn)NeAk0QKr9+qFUIUhAAC&g`2PHpInSJFhr!C`I*K2Q|_6LLJ*XHH;=8biATDRWzE}u?@t=}t)VfUdky}x<5`t9sP"
    b"_x(l9dw73vdDt$UpEu__Z+|P*W*?g$>)px0`AOlVd0Kqz*1NODY41bvp*SiYK7M@M8U21^4J-Tga;f+BbA4L-x-*`R8z1N6;bE=i"
    b"eH<6+C$*kFI4_P*rk&OM^ZV9lP=8*2K6omhJF{i|vGDGBe!i$ot={tJthGA&@TPF^QNI~~p4(pv??(G)!%nMq_O@~}yubQVnC`!~"
    b"z18wiFWl?rbK`t|bT+>_`FvG=JQ`Q#7qx5W?7H=7HTrn5bMa+0Xc_LbQo25!T+GieE=rH>`lk;U;~nSC__9)X+dga^?suHhm!k9b"
    b"rhI+5n%Tb(9}W)f!Oi`&SN_d8XuI{3lJ$5qJDt6s8}Gd4!|3vp@zuC`I&WRgt{y%Q_9wqzj)#lY>64)syS?kdLCdh0rQgO+H}5Zs"
    b"pLf2N`kkY<{jbyZ<8|3M)ZgD%rbWcdap~%0dO51^3@#r&j*6CZx@<jPe)w41e|&rWyU`yX^+v@{M!E35=yglR(VPC~+VJA3J*Zz?"
    b"ek`}oKP-FBxbe`h8_q@J?4a_=`OWT^3;J{8wB4>d2Tki;=fWEt);{g@9>-1ROXKYHY_!<<ZB)EBI=?U9e)V=f_l%3qyGiTA^4(0o"
    b"HhNc!!L&I1Fudu19@-OkHu`j0YuKMp&)!wOoEQhc|9*7w`^Q;fzxHlu?ca=63;W^x>*?xz@p$!iSSnl&`}@n$es_P+9ljm*hpoy<"
    b"vG;D${{pv<NTfC-f9UU39f;X!`zao1?qjiF)43i^tb6V<#$H){haR#!5bkO<W=5<salRnAp5jKtn7ox~I7}#qxHix*^g@ZWpAk8u"
    b"j+BWPx8U_eeX_!d4z20(rnTSgwL1+}%c5oZ&`p$5DC5;?lBFKSU>j)kc6wc1*HKS;Nam&MMyJ_6ZKbp$eW}pyBBdRgt4h?a+pBeY"
    b"8qjci*Bj55>3US%H!2l`F$V~Ic4g%b^FPqp*rc<OvYME&Hhlnb&ubH4EiB&vLTRme?#z9KZxj4x4bT^IVh`_aRZH7Wv6cZf!7Iy|"
    b"t>!CeII|WA*z_%bDcS2{;^`o|#^iP$(010_S3PBi?P?0B4<wMHY2!(pQBoeVCbDNfD8y$x!Xdhw!hDSN8)C%KLDr^}wrOm)LMSUV"
    b"BNjWr;qC91WGh6sxxxS>C;$y~Wd``IO)h~61Hq4`17d)bdauI`YQuH54Q7=9)&iEcv?tF>?WEg)ZM23%<T4cf>7c*P{=tv(&ihWR"
    b"9A!0O35kQ8wPW^?Fxwq_SjcO!B5=Vz$?ZJozfi5_R5Xy7H&;ZkTa8n*+p4_-vWZL4^lWQR$;i`U+SfZx-$avX*)gIx5;f$o%0vMy"
    b"abB7-LuWB%gpL_x$VsAsfFqxl*1fsH<IYr6+Y;{rE{pi=ixi&&v5lkVWk%%HbZWWJIglyC=`5e<QoL}~tW!kyo$~s%VjPfFq?FlM"
    b"LMIu4{H<3zS8jl+D7_DaCN|c8Q92(~Ee;?7cBuLtxl}GfkfV4i!|hGRg@BMFzO!9~Myn|@_=5+OM0l)?0OmDiJ@`j*iLbzkI2?_T"
    b"NM*q+Y-~s^*h0G!Ye%62xD`}YH&;NvGx)bJ(Y?o=uBs7C@SJ;)ktmCPlI;n&r(oGwbw}{$_Zy5B_m=4{C+6UJFtJT*FjyfON*~c0"
    b"0tjd5KFe&JgoIb^o|)pLBw7oC*(hfX6X;d%rppX$3m5pP8OE}yS_aYxsI{75G$xfQ0`6}ynV2KXfmKY<2)_YxF}JVq5LOr;VHAoP"
    b"ZeQd8AG*I&TtqmF&<lPuANZS@{j?yjTt<toTP>nTdAVg>*!s^{ZfNAh0x-xO3<q)TDM`!-kzEE6W<qNBl(#pvR`aY0d!%K8P)rSg"
    b"^wG1ItA*KLc^h&vQtQ4SClec+Q|DY?<G*QmY<TqSamM|b<LzI)GV*`NY<s-8Au!?j&3y*^StV}D=q%YFeGOf3;98t7Hke?vte0#e"
    b"Wj|rTg2g!^A=!Fr^tR6?Mare)%x@l4;@>P}e-qata=ByguvjjJ&JJV1E^iDt97T>e;>hqi7sCMf-hg>)gv}%1H}Wqde*?fOn$$n~"
    b"`-b0cEY><UAnzk=4f)#`mE`?^o;2RA+Pml?MAf@J-*3y<#HFRA<6X$OB?ZX0<$B7=P4}Zf6!^%*3=#7~xi4&YpFXsYV`|hNIOf!C"
    b"6<Oxx!GTdUfm#peuGzO{O!$^MZKm!&RZ6h$HAep^jam*p=mu6^%N1}-i}BQ<3D}ngF+{)tqkEUqPtr=dV{CT6Y(4}1Ngu@?#nEY#"
    b"K@O5AUMR@XGC-ha54Q#I2X{oop6{BqzTMaKEtj_*Cb1TDS&N&q=86_$)H;oBqo>?ly}4??zuG=ftvP$7`%z(Q#$>?{yXbf6vzifO"
    b"9&a?94^~s&?Nr&PPKx8rnF~KWSj{NL(jUVU;&ZYOm~avogQ-zDD45QW<d&gFr|fydBbWrbmBfqk+MTlGm=Y&_m4j_Qy!9E1k6`@x"
    b"2;aN%oVaxI)zHfkSM2y%x~^a1HpY%FLnr=D8M+S2I)qCL%30xOtcM4u-D}00kCx=`ACPQSOTiEE9)Dbb^ic>2KJ*;Uzoc{0-*=&x"
    b"vu|AesW?oc-r>3pC?_dPak#$ICir@|%~!Yn<bNYE>%F_i4aa(E4n~C|Mme0oMd+B{kW2r_JcRs$vO^BQyTK?dKAaDuZGcq*4r09k"
    b"Z{e6chp>qpvkBmfI)r7Q9u9(b%N%8Njc2J%aOA92dLzyv8w1j*z3-69Na<cTv8oVdiJXr{&cLxI_>iMP3X5+uMJPIb)=$lP*Su0D"
    b"^Dmmx>Eh3@&ogz<N%2KoT-I>NtE0bmR~b9^V-1H^{PeidAp@n;%kWP}&99v-49#~VKE(mOKRv~2oE{e4#2}xUy>7aaX|<!%dLvbP"
    b"3Dt^j^*b@z5w%`xIvCLo?Kf#1e9R*yvhV28k5^f$R!f=7EcyG4rGnG9<1eWTm3)iGQ}qt@VqtgUJW!G%@}jDD_hFZI2rrqR5ZjdH"
    b"mpS)|OFvh_;bW#dG2xR*SB=R<fv8!&rrg`J6}o0H$GrK10w18WZB2de>E+m+ukOb_<=B0#1PWPUC^As&zwhjm<N}R+F(q*NU_?X7"
    b"&F0GW^Kv|&?Rw4-vwibu`21dk0szHza_&%bJ<XX;<z)wQIe5i1aCz=9?RwlB+8qWi(~)t#FFDU0XlUct;NSxRN*g=JUcY`_W~xK{"
    b"1da^d`NwdOnDaI7^tYms=ie_B1ruzzFV$NN#?%4d`iB}V)}WXpK)X8x=#!yTkxc6fkMW4eTFWO_8@No)!kbvD<k4@uT+v___}h`L"
    b"83*Zk_wZw^p}`vFNb2U#%JeK=13;KO<_Wl^NrP;s!DR9p0=57v7`XYnpW~ckx{pz(^B2RW`U2f!#Hr-9Un75tY7fj-7B~SXI!X-G"
    b"(QJ7M19hazJl>d9-{mSU^(Tzh7+(|c{I@v(aQ=>|5VYt!Y0p$0LQv{D(|FTqoSW}E%^n$S3Io!x<P&bW?DTthc==f;O)mV2+(LMy"
    b"0TOGdOhl{8a?jv0c-k-%xC=8-cy6HC^+Ywfj6?Mz3e+&S^Q}4_P94*pVyJcel`~tcmL@8{!}keO8Z;{m)Vo`i<{ym(^6<GYIEyj9"
    b"VemYu(Q8+=R{Pv+cg*XHkI6d=z5%42eZz8L=U{xc-|C%I%n0{-2>jZ>_HL0Uz1zcN41ltn(^EI=SP(k$?G^nfVAU*O%2O=YjuUfF"
    b"BMr2n>o0bL4G2P&Q6If#^P@@M(5geyb8f`*=x&^eE0xifDTQ!kk<->vc<$)6AmzUszP_KlR?yZyV$tL*o3NOG1g>rhBN@(Z1_j0+"
    b"z}|1j7q8{T609*XC?6sWq7Ao)UCl)}D=opVXjn)smu3@=<TVp^ZDLLPL+e<^eHQ@AD)Kh2J+LtaARa;<iKohJcRw_}YL%^1<hkJ6"
    b"oeznydO*sFt@J*07}t#qi9H&@l2k2Y!(!X&fjmxDY18pc9}%|oJ18WLD{FyU3`83STo%!o3ED8G(;M#L<jF%cpo_t)M64$R<IT(u"
    b"CGDOPuS&CFVD;dPz|{@R$=I5aKk39quVMyDDUf2G8$-wC6&<0CJ%cSAY^<=5nFYSv-muMJlCzbt0dN()CV54HXxV!%sunag08)^4"
    b"N_v2{pF`x-q(C7CC%)vNGg#)N;|5C3wd)Ia1DN^ER+;t1#A32dI9%CVs8e7dGo>iu9C(T-zFt3aIHVRHb2*XXZw$v>dtoE9!9C6v"
    b"gDK;k+#gW$%2AW0yZ~_vMY7{i%i*gLaist+ko!Nc?AgHH%s%x~RmTycl=(FY6T|X%(8!UrPf<;4u<VN(+R+*CnYgO#D<kqsXBr_C"
    b"Tzy!u{Y>4f*q-`X+_-4&nUqjbdJ&}G?(8UK-)vjoyG0$&lIH+}yR>FDde$M1cTPc4SGOO{!qI%sD;GfJpjQ@iQ<J2o%3O-%j=q_B"
    b"s|6+L9nv&8IPoWj3^K`+z{<8K6YOFLiQ|#q9>IP#H}T+_?BH(g9mt&g`jzd0cZ9$TGl?O}`V*6pwgjFto;{J^Y|~r~48*7WiyXee"
    b"WCqp@N5FG1ce(aau^6FKwG04?x+n4{!hlW8S?7_Bf_#vop=#e7iJnjgG*OymzE;tER@?_&lE&&*rN}&gjwoQAv}>JH^SaYMYqlCJ"
    b"%ejyhRcLtj-ftxt7K6kANTf4hZs&E?AI!!b0h(e`Y0h;qp3s3<EJ}(^BB0?9<O^0Dsvyp0AcGr8({9AlwEHcn*6PA`;gV%ZWg`g)"
    b"DK8jKeu>f=oIM2Ievnm|rS`^ZucRl$`LaOzAXycksFscz0{)EcCv)UHVa3)+wnBS4cb|DA6EVm;YfvHRN&-an_Aa72qXdy*ke;rg"
    b"Vu*bt57$mq>chkaRqC<7Uy7*-v34P!R<5LB%h#_f^z(0pa#_>!`5iXwEe&u?|KBOy-5wvu%XQF1{lw4evAV-X-vf~3@;f>8g<g14"
    b"U*vYZ)ilRm<?$P$PZX7I%Bg?Mc)kV}N4EnHj&%;1vop*FxJOyM?VL&#4Fu8yG}IYkaWZ1(`~pxEY4*MiXQX-2_)sjU8prhz(dmiR"
    b"cdDv0SriL)Y9e$x(ft0XcHWtt+NF6?>ozpX(P%ybJ(;`o0<B`^yGFg&?xYRoT2m8i#rp$wo4+@-(Cv_&wyN6wc-6aT^qT2;-uo+O"
    b"!Y&bKiGy|9H=TOJthX;On>}qgpHBv3%b8XGR5^CS2KhO~)o*E|vbt6t)gi40?UgHFGAtpT8!Nw@HVDHXlVx$P0@{z^ykg86d*Y)l"
    b";>pmtryS=Aw=eQ;^Y>O`J%kuO*g8CTYzOdMh9DGAp=^|D<irYEcEqotMgd2DI$rz^9u53hE;3kxO7s5JD*H+-VYTIlFFMO-z!+Eb"
    b"n*5IYWs7+Y_7(#Y8Fam(C$!9|nG=~#nFS-_6)I>=L+UP$U6PXXWa$klP4}B+5q66E#6>G`q7@)Hjy2o&**b#0A2bq0Q-vK+cHYyF"
    b"h7)w8v=8<(v(6&5z0C!eq(+pZ36vwRv8O;h;3-iLHPvX5Q$_lLg@B>ANICElK&NdzV+fyW1Z`;)kp#d*xZW~rDse&sy&4~Somw58"
    b"rE$o}(S^6V`s+a{FO;bvGdHZq$2Tm|TMa-~l^MUIhtNzpe<Cfvg#qu_SkY1g8=evhX9m!KtWu@GyJ)333G2K5TxpoLPL;ar(I=3r"
    b";olU_hHzc*r&QfW)R2cc@er^5?{QBoPf>Rex+2K)NjexND^I6>X@EzZ?^{&kg_aBw?P7u<NPYEKFR2>-D65*0Cof{mL|(d+V;H{Q"
    b"!RF%4ttH3AcWhkzwS;5GP)4#vIL9jdcPypN@FKQV2u(Gf(h(u-1D4gTSWU6O1W+5G9gX&xhPkSp3I0VX4#@_OSqb_1CB<M8>haPR"
    b"pPYe=DP&9#=Fl==`8_N;2+a98V8~^o^M|gI*J)pET$kz%qs$%@;Q=3t9wZ@;M$kTWt9Olqj79^E_`W^lb`fZ*p8RKErd>4;+xW-R"
    b"Xr%ti;}-R_F>TEc)@RmOi~n7O2X|36udn{rti$wnSc{UJBd$a-b7|dcevtyo(@PLMCRD2?`d`2R*h4JFk>Bx4U_|g#-npU`q^wAC"
    b"su!w;yF73Q#sQt1{J*lG8Zl<eL2;iK#-JOAZn*dvttN3MgaLMlG9?u453O@iuYNx@Hg>=?PSO37$4oQnoP;}$bYjg8b{$9BAciG`"
    b"KcWj_7ZjIF=2D>E9jCt85#P}Db_ZXfKi3u+f!Ty5MnXP|E^FdpDaY?XY9C$8mc^@$WU(cH(@L-P4ogUA3J2mo1C+ugM;55|1hZkg"
    b"qj(d9sFs2rF$4k(<CRbtzaUB279wI_H44R2`QWf}r1}Vn9NLk7V8<p66W%or_M0b{yWP`PU0JO96UW2UnnW1`wn;XJ*c4eI44ZlP"
    b"B(OVH5F~=<`Im$|$kW{YtKcXgyQ35M&*%u90#s6QdLCE3hb#8!NJzH>%Ub`LN*1s}F^MI`mfOdOIi?O6AuH={b)aL{EtU4r_|*y2"
    b"k>9dL;ciDtp$tu^{IkQLS2@1>jtew|BbF>e2qho}U!M&uRy6^Q)xc?ombW?8^!W<VL;Mdt$E6^Of$)nvpWQPHI~p}jt`c<z8-P+^"
    b"Cc>N2zcvd6ya1y^a4<_D8mHpaE+pk!;Ul4nruwIT6)J`kfOTeQX#~h(o)-$3^WmppZB&*HhJX^HWGc*JupO=zKwq$M-g5G|6>2&z"
    b"W?V+?1dt_S6U^|8-5RB1qjIOI6KA=c*aDCjbFXStcEav5@I#|J;wp3lc>sC{&vpvOci#o&V3o)sB;Xsqo!U!_XR8(wGy<fEWt^(L"
    b"FlpYWc_@f@Q71%9f#@l^l0#QVjKlEqnquq&Y;4z>C}m)dbiEAED#0^L$yvxr?a6fx{F8hFGp7%zVGiH~IamZJ7h~NFy;2@o!0PGg"
    b"ng|)USH}NY$RqM*Oj{?vZ@s~M!EXMGkJs(qMWfs7n&=!<Z)1>cuVHph&P30fE=^uxljjowiJD?e0x$sSpum-Z<)M}}9pb6mGI2oS"
    b"7577iIGeze5~OK5hz?KYe6?JxmQ{2sRN3zeeJ3hJ`2B;$af2zUnStcll>7?%#@9tdMT$dUH5a;A@8@$C8Zlih6X_uTs+>7bHm3L<"
    b"!F2?JJHMA%$sp9c0{=33MweL1+W=RYv)t`J@4}A|(J1j3*ZMLAa-m!V&Nz-##j>G_{O>)MiKNcI77{EZ&fTv<#FxW*<k$~@D{7Pr"
    b"dcIm^PeSXIH5Awa_A>txp58)_9b*G#ApPTPm2{^C6VRwGnv^l9^SbCPB#PEb<-o{H0OH=nMo=pL-hlL%v2*ebMr#%3<?&#>g9!Kk"
    b"efts?Ok4n3I8T33cl<p93cCdPRgLW-YMAGv>d2V|(4vX00x^joWh9fbP)8ILh*$)yd$oGV^Wo8JmROFwoG3}5o>V9jDkX7Awzslr"
    b"2FDc-ET5~UUd<J6MW%9g3MOzvM$1t#(DU8!cNzDWZH7V!VSC(bLg6xi8`<XQ{)ygyi@|4>X&Hz@^wf4RX*cswWsdRDa>giJSju?r"
    b"Eq8%@+|vQ~(+ql;Q31pD_Wns8$w93ly`Uc!4>bz*t{fH)E6D;o)%BHzQkBF7q1KR5W{$(<?ec3S^F(CY{sefp-t%nPfh)x$7DWRQ"
    b"t^T&4bWWS6sutP5_`c#Zb7IYyug3S}3DFJAqLi1fJJ!tDq}dT`mf6PA3i38W-UeJBy6*aUA7V28TZxRH$o=4tu^2ylz(`H_7;)nU"
    b"cWZHGGr;i>_Mu`8A?yX7js9rde!G0ebdAoGZ&h?l;u|LL+kv;<MxNRzlA(T&WHJUtU1L8>{O5rEH28C4uz|dVLss#B$9#kEcfbct"
    b"mHRr%T{8IAR&<^|%<sJtg5@@F=wP^r)&~_wq$(~O_x3-Y+I=08_|p|}0+AsIK(2Q?p&s@_^I9VW;jui{<O`-^#=t#=1@3WtkneaL"
    b"FOc0Qm)H&S{j3v{e9wq#e-Fpsqs0YypRSqn`^ktHS`R3VM@FZ3&D+#INu)vA;wueOTOZ-uL0ao<4DtJ>VhGo{2wYzjM*Ka~1VwAa"
    b"&e1(rzE!eGQS;QDVSEJtT9(=<hStKUL)#m;PTxiZmmxNj@3~rU*LT7Mq*emJu!}KNLkY!IlPJsanQNoje0i~O%&+5PG%FseR29p;"
    b"r{DK#?mdP7U$c6wY~J+2YVG>keAno7o9(N-(0dO^lxgv9IdyjzJpgveWkBQAF{>)pRR^)zU143ou{~K-RbUXvAz`_T8Eshwb3Riw"
    b"b9_?eJnv4A9<o0`d-#mGVg?Ti-Q$Il^2RyAahG_xvrC^oNiM^|jdFg|%$~y3eYA^(-GPf52JD|b6KcnHl~3pL=uK=ID<Wfa0yR8j"
    b"Ur;)j_1B)=18lNqM5*66Oi+FCXt`AtUATftu=@1Ax4P{EgMFRxV~AEXkn&r%eWm0Eu1yY4Gy4mvI`i3cpt_H{_bVqG8r~S^@!@gQ"
    b"M?lj7ShL})*)9UwC=_6j<@3U>UR%qtu+Wp{6-FKXmf`!N1YjV}lkz4n7>f~bd&XXYD&TUUFkuA|!{WRopC{}RR%GPUWimTV*rzhi"
    b"h*}^EZ1Q<$ME9_Am&AYb#>igg;v;B0K_?Y!s-C^ab^tz;5=xrgdac#S$K1BiK|(BcX#$<Z{}RDOxptSLe6(nlUrmTI%1gtH2s+Ho"
    b"0_W4{blRO`mGr)ONla1q8KjkI<H=cyq5&J^lQ*C34Oi0zNVPO`rmdJQtFUw%E^R;~^5f#EtHdnjv9T#FmBfvtkl{uW&&A8KOBJFU"
    b"N@v4_Ll!SqO1lTo%}3+N<mWnvIGQt=`N~8Mv^SqTqAnU5prporNOG|2kv+oDTcV9sg;75LLtB4<Yp57Tj8+rmzxyjxf*@|^;tg-r"
    b"kTja?n!CeV?R-A6*NG9BS6JYNKm(AsG!Q`Z9RRD-xNg-xnp9!6n@>L_e^nY!g9#AHN4O-2EFJSKifB?`Q4AIkQFt(Ptos>A$<AOe"
    b">fwm`ajemti*BZ-s85KqGv*FdRaeW=Zbc=Ghjkn$2ugseIkrp<o2^0D#30axb3*DLl5*SpL}r~j^ucMEjStuDPLCfwMOAi!5Wj6t"
    b"ARiESh7H;{Jyu?LFOiGDGAGp+!<R~Y&#NyyRe7Q0V(W`T7%`5#ShP(1S$nFpI!li%yGPCNrp}<m+`-M9*>kcS_<hmp0^Izz$IU0M"
    b"b#AqBFlLq$*6wn?IH9P38z#+Y{*Gr7+RM(n2FwW6>F;W-=4lQ0NYyso^5S};8zAuykX(-xd%^xNYMXj32i-WDk*nZQxw2WO#enB$"
    b"M?aL((ZPW#MT3xX9{-ZKAb*gouD!oD2Hb`?jSRMlY*TzK$dqtS+VuT!V>%0rfYvB+vdw&BsGkhks0}N8pP&@oM(Ye+kxb@K0TZ(("
    b"libs-5&Br*$DV{w<k?cfu4lDoOI-(<O^4+WvKCl^{sc(*_@)`-#)vyLfjf;lCeq_vUK&0P!|kyk6H+hZWb(0FsT-t)T`kbY<FdGb"
    b"zzdp(oAmK^@`XySRrEQNm$4yfMqCo20@Mm{$rHFgS&%{WQo|_*VG32{Pn8Vpz`-1=_!0G6YHRZW)&yPDzB5x3tyonXb20ydt_o?d"
    b"!-_V!d>R1B>y-j~i0Mj90k#$gNKPT(hax2wlA~u<j1vc2Td*wt<x+Y5hu78e^2bEg4MrN6m}*J}QY;|0HwA7+^sNqhGwd?4k)*H5"
    b"%2cz6D9L+kgx@p{b&dW6seb9sp9Q5w&<2|j0!Ck=(qJ;5FLDV|fHFw;vi+vPXhGZ)?ia}jzx)Dc(ln8>m?o8pH%)wPnkqYnOhxg_"
    b"{{v7<0|XQR000O8001EXIWX!7`~?62^bi059smFUc42I3WMOn^Z*DJkF)}hQV{db5ZC_z_F)nIzZ*J{Z+m0K@5q;NJ4EQV&eZS-("
    b"fGr~y;6w_vfPo+g2GzISfrcDrX1EL4(QAGnU!m{tpX5t&dbvw-cWEyL_`wE3kONNl>FTQLs#DcJzG#|7>BiL!jd}5hX7TRg;&t=7"
    b"r)lb9!<Rz5qHS8dtg!87n#WA53d@eM!n{s78?O~fSBw^cg~S|2xXu(fW3*ej&ciTGvE9%dui8M<?N&)EO-1|2xQr@g8@Y&?Czp#P"
    b"nX(DQ$#J=pah=Dmr+FCbQoUqS?8dKXOjY?d4yz4~-88I$_z_c>oMxK0Q(dvi>(s3;Z`WV~cI<$Qw?nhJ`Uq>OZ*Gm}OV?2R=eC=="
    b"xf|9ET@yAAeO_Scr`tWJZncFj-SJkNE11Rh?-=Q0!t3AfUNP|1_q=`o?bjELF!I#~11}GATrZ9N@aBg``=$18epuX1{o@|9h?{L2"
    b"KgK>+dnDU^_Omx*H|MFHBCX@FhO_2eJtgcO(Rb_IhHWW%Y<FnPbE}xtVh@^EX=-nV5zh^9J+13eS#j8?o<r$!YIApaHN)%uFyctZ"
    b"Ds3LOc@Iq8Wj9mb&fTgy{@|Fp&Gn|esylQ;YBzPMky>lz#mgt4Z9nB5Mw$8%OZEtK{Xh~o);goSbM7hbAWSo-l=RX(5mz0xGrx?q"
    b"s`d+`9*Y8?9ylPws=b<aGT8%J!*<?m=SOx*?mW~pCvgYugk;KFbxPg|YlXF%o0HIkNbb3GmV0wb=u?}uI3Y0Q2TB@itWvQ04)|$*"
    b"_|vc*V{TU+5_7sDp-s&-mL18$lJQ00$0-C$F?jC_#+(j@=j4*eCfTfsajz+BEd?`1#Sr!hvnV&vWzKO%AYRV{;_Ox*c?e`2Qlgn+"
    b"|KXwkEt7|wSPzKJ8lyGrV?V^lU~UiKd8Bw`%~3e#beX4RoUW^pN(x&@dKbKk+7u6$YYNWE;$dz8PlDWpSJ^15$lH>+kHlpn<8)%j"
    b"tZ?0>JhWh-epuhj4@$aZtY;*Ih{>C1qgAeCL7XW|EOOFD_@ERtwZ$bBQ%O$7B6W1McofQG1|#G(Oshd~zYDYAZ;o@}SY#}8(~^9#"
    b"+VPT=DVF1p@It5}ZNagH<cr~|n8K7Y@xd<DyQjCwQt_-qRXQq`bxKab4aTJasYEu}U^!W-Gt*H=cvUDJvn&L%aPFQaKfO4Lza1Cz"
    b"bGcZZ;9@KP&&9uQF6K_-dk!I6YoOoHAdlEicq61Zi;$7>?tz}C2^qA;rEupGvU{G8jnQ75Psm^%nWPIrQqT#F7!*&zCz(;Aq|-=q"
    b"%}GY*L4`gF@<ur%rVPbN68Tv|R=+kOGikn*kOS%-mB_qhMhOm<2?gyVA!W%+;qfrBkm1RS$X(%vT+t?YEK+E0pCja~8R(G`&lHWx"
    b"HV7ng1ObEP(G}yrwozH<a;;{Da^j^Fff8tCj4}PD2ss%MrAOzTNpPRIiPErAD0mL8W|2uywQ=xMRM6jX!-eEZ2B#%M<ew(w_3&!?"
    b"xQ^#B^8LV(!u9d?U32lbx36~tzYZgF{mYEZp5fy2n79xU^h<*lh24iJ68a;Mj$%QifQymSQA(=~6FLcmPpzHYnuHmF+F?aNePk+!"
    b"=Ym#o%PbKw!bzs+b1*RxvLU5H!lFl0HO-AQ=*kKUImA#zK*WJyaOpcQXg#5!Vb+jJXi-qGrIP|b8A6B&kwemwPn4Y}>y=4K3LXNw"
    b"7Sd=I`I$kB2C=dTI;j}3N=A}d@l-(B!4*c)TTq&T=MqPBGlPALC(6oZg^uG<(C+VfeRmDY%<Jvpnuoxs6jv{nw;^&Lz`Kicxmn&`"
    b"nwx*&F8NJ^SgUvIpFZOq;eBAsN8QI$^k3?xd-(VD0Gn>z44Zk`G=Ds?;J^R=&jEjdT)V^8&nf)7?~b$q;|`Zi&Cur0fBn-5^!q%c"
    b"etgje$S_d(PoH<by-U=^4fTCHWdPHz@GnsVg}SS3_ZREx;5~*fwN&0aW%SRXZgcWT^zJGq8H%A)#(8vBASqMN^~I+b{{v7<0|XQR"
    b"000O8bb5AO?tTt6p$`B6A1?p^9RL6TbY*jNb1!dmb7L_wGB0Lfb97&GWpi_BZ*DGddA%BIZ`(%lyMDzU50@hyMUiCZQ6VbMRpi)L"
    b"yA~`r?bQ($6uFYw@C80B`O^INo0(mb%ZHK%2h>Pxavw9Z^PX86hH(*QBC(y!dl2k;xty_$mjpXI5p3sW_snLSJcQXOw0#ytuJBp3"
    b"VcET4u}Hl59`^d_z%Yzn&kN!x$(WNp#v<))k|>aSqsUL0n)H*LJGOH#iq*fTQ7G32HlQn(Ie{FEVbJ&1#rOhVi=9ax#*cDU<^`fy"
    b"0%UEt6XkfUK1+Qe;+|aP!x4EP!n{~|2?Mhz%n~3_E=e6b$#~!;CAjk?|K;NC?RlSF{Pgen?DpdNCw}wphdx_e{5rqni)F7jyS$$L"
    b"$j^UcQ#O9Zhr=QM@0~4{Fz|BNn=O9k%gc+|99~B-@#FkI{QUazEkC<Cy_(aa-r{Ed{$l=1fvR{tpI^K?zr__N!#+DXdEM*v{#CNj"
    b"4D5aC{Z~v!R?iiiQgEEaWLlFRgP*ksoqGU*tTQ>^c)sA=8YCi({0CuLgBZ4iS$a2KvFFSnX*~}`6s4)d6EAfhIDr_%k2`}PCL+s|"
    b"Q1X8Ozc~uYOtZwKg_Z?WB0XNpQ!mJU8?}cQ)S0+i(H7WS&jH$+l;0U=zl_FXzPz~NSEuhTX2y!vlSbnHK@^M7G?KMpF*_~yOQ;%+"
    b"#RMGJc1<7l5K7Bp)2YM`v^u_>rtC~Dy#m&Hp#p`+;M@znjB_&;{-$4o?6adjbK;zP07p!Jib7#k_(_}c&~qZ7LaEZvGk$tAJLfkS"
    b"%h~%rzMfxS|Hx<8Z|C%O1rKuacuWI}o9kPCdU;vB%zvHFs<)f@>05Yn@c%qXqNEf3Knl@`!Zg!JAw&S;9be3P<wiW?K$>}5EcI1r"
    b"bO{HG@dd1{HWtEr_wxn6y||j+@a63Ea;`*(Ki;Nd9B2tc-c_u_pK7`e*^g|Oqh=xkSY)isN*)?P(<X)e8u)Mdv3)<<aVJl+DByYQ"
    b"+L@T%Cb?*EW1Xi!Ye_f0*B8WKO=1gcn!K;A0sy$gG26<bt49NQ?r?$fr>%8Op!toR`x#6kqw6ysC`FQ!e@FU<_1Q!OQ6_k52eB_)"
    b"m_Gw&FFMyG!WVW*i;z1Fg$lfggT=aDxGkYn$_n;(&)2ZKQ;*IrPnYNXhts95LWv!8?YIH1o?dk=Mn~BR9@j4~e$&^>bJ+o`H)S*%"
    b"I6PlJW`Z4+z^nlp8DHm{jY!Nw2XLF!66qii0T1k$$KWIj()%T-hOsM@w(EkEPNR)k&|@8jY*tL{GxT#MK{Rn_=PvOwQQO<t*S#%H"
    b"K;%yLHKcV<#r~+du`bZ4CU}_PeheWLLf&xy9sQ*x9G!Tdl(-ln`sI*SDb(NDGK-v#%t^8#6QRBKMM^2l#air{rt*y9D0}d1$a5Y*"
    b"Kf#1%%bS4)=@#a*#12ykW1!vOPzAe(kP}8S8-g){Dj{W&!dHPvGe{{qHSct>;MZqo%lWOQdq4y(rcF;PY1nbhfx}x!e@e3fVx!F_"
    b"72wq&8r$Jkn6$5tK>BQK)qN^>-MW14<nD<A@|2ydFf6W(5BpcgANKC>!+r?=UpdC4<vo>hVvwk;_o<?%wYrq>eH4A<u-B{yKPgO)"
    b"c-V)GW$T4gg@F!JymaUc_*A9EnwRZ&+4&q8&EG=`cYR~5tX|7~gD?CYl$xiHA?QlxIouYh*>>{-2q+;3PG@;~H(IejrYwPU(>04!"
    b"5u8Mk9KvIn9X^Nb@91bWw%D6DY+QNT>>)1H1EE9q5vO;??fb>6;c#rM@Pu9p$!x0cxFh2jp~T?taEz+Dh|=uY>Dw7wUcVbNNg!zn"
    b"s{ZNw5i3u|(kM?HO-W0L#~Xs!tFj*{6_xye26||HrEsMC;+m?-C5Plv=*?5wX=!*UL#tzv+C;7e6u*w9E3VW6PnJBk^dC4jbcgKC"
    b"v@o1Ea_FS3;JUS_5a)n8F&peNjIyryIO)tWx&vvA)I-a)m|73KtqmHLAl{E?myI%`wO9CX#PTGKV@|$>w$@ox@~r^|(JG%_I*CH8"
    b"m4S)9BjT(c&oOm9!|cUaVWJO9>ZH}u8<?$4DpeFg4(1xgnk{Qo>bhPj>|rH*u>D;8zq(kmMq)g~8-?vJWl_lu+kLP@NAL|~9tBhA"
    b"Sv&bUceeuJ(nQVMJ!j?_IlyKrUY%xl55;Il9{NVXZPWx<(*vr&3(c~o?iVCHYs0CFyCs8K7?BKs;Az$(OX-x91A~+X+$2#lrQdZN"
    b"x_HW*yh|qd6FY_5KZvchC$YU$92CE~F@Q1P(mut`WcYgjnN8Ry!2KDjWU2_8(l4Bx)DABtf6%VR{z7Uia!R7Bp|)Dr)aL0_N~YV="
    b"93N6bzRg9NnM!m;>HpqyMYKr7gC}+e>;6FY1zKh=hfy!(QzJ!*!i~4(AH`$Az9@CoYr7gtYz*|p%Ax?KbtPE|xENJ%VEEmJwhu1b"
    b"kCHxvwA_K<DqLBhR+JL=(Nxkh5tYOa)J$zmFI@u=7<SQ6>HRziG35Kl0HsWXK=P0VjV7ZPE7Yfw1_&@9d~-+^ga0c12<-GD-+69^"
    b"eJRsK9PIn=+32Okp0Lpi3;f^+VbR1B(2&>Y90}gA4&+{V+xx5rWjt&`sjzi`fW27`LD`hQ=~(x+3nf481Gjef2u^JDaw7i#)C%Cr"
    b"qWtQyO29R$w3<uG+pJ5go3(ucUu{*LS;=rHJfsG5&>}6IRXRlnz*nhwBy)QA5p4CE)L)6Dw6jTqWp7%6y|<IpvXHNeGAU+DZ|)!|"
    b"f15T9pzc$W?Yd-rt+RTkbBR1u?Y;6*N}8)d7I8@=Fwa<fTf?&2E}%3mKn(RO*}4hOlHYAPbbzSYGW_mvN4mu}ooub$#jto&Qu|xo"
    b"GfWP{RbJGIf;dVcaj295+^Kd<5^U8*?(8ae9I#R&_0;Ri=!lrU62EHo{#mBVvl)h=ye*X`MF;PnskF!pvjWVs(ZBfUTw~vML?9si"
    b"L(Oi74Af)^+kBrc9%N_O#dN9k2VXpTuks&#WzA?hvONsOCz~1gcsE>0WhcU<s*n0?B$<b_aj1W{DIHTjlA-(LiB8ZHy#%c^(PzTQ"
    b"YjRD)@o}{sZ&4zbJeXQEqE)X-|5ag;1dMtz8}d8$jz<mWSCLiU3nGDhC!s8p8kbT^><>xn6E=SFf(q5+vD|W>hrp)3dO*kRJArg}"
    b"yS_#ZGOw5b?rLY0JWHY-;=7X_kB0YDz_rNb2p>DqXy0~{*pHf{!M*$D-d&^V5qo=TWrI>SGan?eo#*VL#HC;k!hdA{P-?Qe+ZWHf"
    b"RXaCQNTfHz{1mvSa(4(CCPfX?B+wwFlR`#71dTm`Fu6a05C@Zv_064XlB@!RU?KH}Q2G@x$UUc^5tt~#95QqpiV<K{!-0a#AQy7Q"
    b"UJ9BX;kd{iO}>4GJgPLI$!|@M;lLwQt`e}-k(w**tnA4=!S-vpMRKv%s%a~gFVK`ke+5m;E()X-fKH^T_#)g|G$<lMG5zJFTPc=G"
    b"P6B(6`IMB|Gt#T03er;)zD!6;sS*HEG+<%Dj^p7Ml!KH>qO0`x1(sI|kJ7I$Jaw>Wx&yJ#AYV1*d{0v-YH8w>DPuRTwh);qQ?;js"
    b"%K_9Q!dV!&bvKbqj@a?a(r+X;#^U9N@Dt5`W}jp*`1~ORYy1!z0}*0t!$jY>HjKgV5f~~`LUyiP&#LK?%3Mwbx;*3?h_TwWlcR2s"
    b"`^@zc;bc+rNOyx&5~owyuI{`jtZIkG<)aS0+*m%zGs|SYnX{`P3^RIBV;04Wbh=clg98U^m(_iB^#dx#!FKR{AV)$FA(u^`a+UA6"
    b"obKE;<%UWs<E;dUZfwnxF?hqALU{o7+Q5$>Q&ShYI|CaoARaH=PK`X<JbNu~c45(^-b$yIlYYssg@i&BgE;bilX4)i7wVn$5mdAF"
    b"fR<P8!T!ep@2o`zI)eF!shFeXY?60xlyDpVL{35(I;sutAZxGE_$VUE^ln?-Zg3Ktc#U=y*zloVWQCyZLJ9@>%2l3@ywONJTP)j7"
    b"Ry$Kc#aCO1bxl&tV#mEMa_h|}*>-9Na8<)<owqjDQodpj#S5CWb&yG&_mnlPdhUyQDD7*Yit<XAYL#B4mU1~Si{xfUGO)c+;x2Uk"
    b"sbbV~lmqy}1DY=_u(D@R!V20Ot>&#8IYt!q)@RSk9W7Q@CxAqpBwj)Po((&~AAWaZ{t19Jt82rNhkw>IDN@x$*dJR-M&X$Xn?+ht"
    b"Gr{gMo;ryT5a8ig8<pnN>P)8KN786W%XZ6>y9u7~Hf*nKnd6*1*!NT2D!QX`VP8$Jf$m5f+S+krL@9DJEJs0L(<Nhvx0DxI?Pe}2"
    b"A7u7)<c23L1uDUIYD1f-BKoUsEpTPAj3=)`%NNXBdJ1KrUo8I$`)&JyS`4GVvhOB*J5D<SPeU^jK_Ayl*(U=lbz{Pe>f<^2EfvH$"
    b"qX_OWUw)qy0`V{fz_uden>d9@;CZtnV@UJHor&BbzesV5>Kmu(ECH!P$b~T%=hR6Kz{Sj+%f$r>kbSWS;KTw@CHO&?Hjj?!`9a8m"
    b"hmMZBpgLFqAQ8HwYB?85Kq+ZzL6VM&2MD9^VMq8)-SAt$NK-92QkXp)4<2Cvl@*=_M6C&0Z{RnB{J~4TwJ+3yMklUKD|TwQy!D_!"
    b"O03n|)pP{u9<;lW&jhEQFQLjsNr2&SfL}{O(nPmLJOj^R;>f_wgE%#%`t=!BDq%JqW1?$7;@gp0)xP7SZPj;hU;|fh;Mu)^97O*_"
    b"Qn}|e6ESr;OhbMzx*M?3U_3VH{#cB^1D2V_>H86<HqH3u$+K9^owzhdsVSz|QJf9bl;bv;Xd27M(9ze7<n~jrrf7?|*$%s0oT*76"
    b"C-ps)YU_8*dPiSx<mWM3^Po0Ah}Nk{9-7~Ip&G~>^lnu_R%=yPUK+E!x|`^IK%BsKpW%9G?Awn9dhGJU83o$Hs89|Pw;O>`3a+|c"
    b"^fDjtX?F~?>8=I1>Rf<+_ls5x(b=oV(7WLZfFxcFTp<saVj^!6CY2i_IxR7#Dg1n-DS4c<!$-N7>Z)i*MHc>*uc>8qG(8p7MWm3p"
    b"n{h%>akzxm?yLuKo*~&*>zmIXz$F~i_ixf1-wxKU&5rm)eW!%ZXiAA>^GgzRL%{0Jiy-ni+GI%xg=(o~6tJB~2W4Mo7-f8(wEE8_"
    b"!f#8Bn#4BTWA97M2D_Y}ytP`Sl*en5Qr%pzC+wsgZg|@c0yTymBCzOTE0I-6&p{sc{s&M?0|XQR000O8gQ9j_Lwhw&WdHyGAOQdX"
    b"9RL6TbY*jNb1!dmb7L_wGB0vvbaHQBVqs)wWiDuCcvX(e4Ztu6L+_c!2r245DBgdBhF{undJ@JwAZG{(s9`8+36O=&V*)clHuwtq"
    b"6o@5|tHF9znW=RZJzq2HmqUDa4g7tyGYNjR@3SXB3c@GAeLNgK3D&F1gwNIE&G)b4^8!#y0|XQR000O8Bcyg+h(NQE9R~maeh~lw"
    b"AOHXWbY*jNb1!dmb7L_wGB0yvUukZ0bYX04VRUJ4ZZ2?ntykS{+eQ|?*HfGwpa7Z5tfe%?t`Q;YsCL)eI58|Y-CbEAM&!`qhT?FC"
    b"Ls@PSpzp9(d$+glb>Bd5(kI#P3`zaOjvWMRKoZRv&iT%FzVkyN#JQ63p3buyie@T$SCUT1&J?{FjfOPLWLc&WEqXz}Por-s%}Xn@"
    b"OxjfER7g7ugb<xhV)UGnDvzwzSxM=<(8f|`sxXo`wqBpfa+amjcD0<z{<ClDB|d3u=?wpNnroxhS5;ozw6<hv!%_hpa5U>lYUbC{"
    b"sBo@hm32C2!<XTkvx}2AuSYbXpF4y<QRVM)eVvN~5<_XMf=7|g^Gb<sy&<Yy-s=T_<V`y?;6%dxVA*cgV9M~e!^#>(W_7zr84}jt"
    b"cRHOvuNm;>a#^N7sX@>0#3~`!v@*?=3BhQgz?<>>19xbtD-$UoW){3KOwvq+p&uAk>TIDrKPcd2Zp(3hLSK<^lz-)d7gj|qtqRk*"
    b"yi!4NBiw;T*~;WKeF45hX4@;R@oH1PKNby&`bjYXc1F3ryA^ehpYBo-O$Tc-yR9x%Jb0~h)p+9K07rHM<M|D$vdSz6M&MCfl}zI_"
    b")6qK><3Pb~=W?!a+Y!NL{ebUa5!P`Z-*p@|e_{;;>+5Sgacxp-RUTR$#%hs9eD1N#O7-5Iuu#THX#iY7Qf1j(+Gyq(F<!i#yznmL"
    b"pL^Y>@BPbQed)b881K>K#rSaVA9C-fN%OnE_ouzd6aNKV@YeQ88xq0~z<FADeoer7HQX4tRgtk)3OsAOEvn$k=&C63pigPC#;Smx"
    b"m~MBRH8%%qGOklQ+onwyD))q$3ZG=zDC}T|Ixs&4fO-j9ld<QbH5R9be+!R)3}62J;%Fo$^d<HD^^-uu55h6zQpr}^r;dN@_50!I"
    b"<TN}z{O)8ZCjPFyI{afXM-Ds5!MJ#N@|t2rWje2#5;HveA)wO~j;{Vo{{%Q!gplvZ$7!ZWE>uLwmL!d4sWO51z(}opXX_!*Q}Nf6"
    b";pM*g6p$yJB82@^FrLEbD<kL7i>gdOuO!VsfGb&eF;zLSe_T*L4Q8Hb*t@q<c<ey8iB{O=*FbQY7VO|X;u?_G>r%h(Z-lc6Wb0{@"
    b"|D2Xjo-hKWPF<*xFZG49?FTcpjMFPsTF<XjNG&5(Sn}S=tWrnDXw!wW?!u`K>j#~OnB|IuP1~ThdFeE<+mdxzB}uvrGJUN;3jG1m"
    b"38pEE`-67GE47ZAV!eGBFr!dS4L+2qvXxdzeDqf2?nbSUH<^|(OfW^`XTAQxq(#kKjs+BVrO>!CZ2^Vx76z1?n>&z$x|Dl$ZRAq>"
    b"uS#ZVlDg{HxHD+PSSqL_mZ@=VyYE!kY>(<Zl98<x^Z+?k3vA1N|K&d}*5m**PePdf1OCB{TwB_w=OBg~fpgcV=L6cw`opuc@YTub"
    b"$%U9a772-|gE^tfqTW-iQ%lH})KDz*5@v|G+JHo~Kr4Np>IWkMq-YKfZJMLQY&Z4pW(auy2)x%yyZ#@!S_5rnRhcf-9NpJRBjO37"
    b"r2A)t#{kxfa6xF36js-ek;?mw6~Ddaw|^J#C(2}~Tpcm1-?k*c4&bKBQMk&TQE#8K!OeV+3SvhHU(nZ&1$?bLuJfx~lPY3^zyI=Y"
    b"H)1*gtbXNT3T|BGt6OYCR>CX3rz5Lu`B7%w?F5d@V5>nDSOX<xOj0A#@ciiQ(fR1ewY2c%$pzY)-}>X89`7&v`v>^?+9l~!TrQt|"
    b"bGcMW`w`sH+4WM{*8TCpog{d3d^|cr7EI8%pVQMvxH*~^MxpO3IzIdEuvV3vmWuDx*|1ICcF}rJYO*MJ26KLW6k$`Sc7})+Bz{q|"
    b">eA(qHm9HmM|{rix(9pyc0*`wHciSk1RV4K>IfT@iNaVMxn!ynVB*HPoyIn9yV-;r;tm~X&f(}Uhi-AZ+&yIAbJOvB*rh}p3=O0#"
    b"#j9KN0K<XByhBAMD>vPg0f`Uh+x46~RF+>}oEn^53X~AM$iQ03Ndr9A>7xZ;Tpm@qs;d^it8hbjG{L!!a--TVp{#zUrYT#W$wI3L"
    b"ym6vWrFd1472c<Ei=C_62Yf$Qd8tqw;8P|yFI}$mf==9Phn{8(VnW=ow&056$ly&H#b@;GqYT`grP?Cx2C99(TTfQK_M-29Zk<Ly"
    b"#AFh!ZsQ8P;5`oo5v&7ma!rV6>i|0h%05n!n~OQv_b|~Gcvs(PsB;EbQ?g||(gx5Ao-5GpupP@zIUnb%bI&9>7R@{9T*axZ3tb}Z"
    b"(|)K;sFt`4lj|@>Z|BK&{l<D9XOW&`?Bm3^I{~#4%A9-sJz2%H*<ZgV?D~f}?>_bfN^9#WCnjXinG(=hCL<<ExhcM#PPW1mqdITW"
    b">-g~EX`gh3B8SVCvt7Ra2T)4`1QY-O00;mhq;_3cB4`>S1polS3jhEc0001VZ*OdKFJowBV{2b^aAaY0WnXD+VP|D7aCv=JZExE)"
    b"5dQ98!MZ3UwUYdnWStiVDAH~SP&7eO3>&(Dpe4%YMv*E>C2@!T_Z>w^Rvpg<4Dsdex#Qh)N4|V9sg0hjxSTNgfU2$CD7hHDM0Ypu"
    b"|42Uaj7h_itDH&83(oWs{dV&)S)|iM=|oV=^k_UD-!hsfN{TJYl(dvfrYC}KRc%qFSt0m(V^j1FJy5~(oebgzeY*aPR!Uh!t4b>n"
    b"NC9ue%Svfj)9Z?A!@Bw3M#)j3Rf#HUH-fKFyKw{4PRLkYXSSPt1F6y7hs)2`xA^SzbaCb;*Pq_MyZsYSpWaU4H_BOoxHJ{ZEa4?x"
    b"voNQY#)Y6}LsnbM44zMa{%LkPk6*_|)jDIO;JSRIn&D4MvS>L%@Z$yA+eH#i#w7}!R6L%g^ZB?Hc0WzIVd!@%YW6{ErNeP8O<g(1"
    b"S>9ry9_woj;VXDXEmv|JbtVOqjla?P>1@7y1{pv&B<KL(2GYcI;5GkYTkO=nEKlw`C|K(~UIo{8cb7rjeCI)Q0GUglP*7_@O<ffH"
    b"$>W|aXFKFo@Ygixu)P#g8d13oAI=wZH-5O7&CgKbMmwR@RD#>EQIEb%?~es9s3q{R<kB5>B9*K(2d1qAYr$G4H@SwG#qeL-O`Pcr"
    b"d&;D>tZ4QRaRdv4i>s@vAZ~~-JL!Y%PB1?^#~$MxpHAN%35*Xo@|J=g#BnkOyNh|~GvLwgqZj|<N$Up~b1^tzur+jfdx=VJN@}x#"
    b"Id2~0sf)6oT=Ye7#QTbFg`&Vi{*5(xu^Wga6Hq2Vrk<8YD7!PZUmiGcqz@p|d29RC$pM>A2-Q{YIttS4Yt1z?h@wZO^8~zEOV&FS"
    b"Jg5E(4BUU?@eiQ?aFXW%+RulpBbN+VIs$ee*fh_<Z3B_^#e{KNMTiMN>4V+~GnwO7;Y}EN-{1I7mCT~a#1Es_{@bWPhb*{&b~I>B"
    b"$?R+>0)_{h=WX9|nFo6p9l(KOF->7bJuoe3WqMO+f`&b*!A5JQN@n$T7sBr3aCDbxXX_ZnpfXFUw`k9(VQ@F(Zeu_y&1|hD%6VqP"
    b"J$8|tWdgoA-rI=#F46RJ0tO5;O<V;3HW@y-|DO8M>HTs#&%X!z8f_;#+=WuGt8x|w)MT6o(N5V@n3OE%6bA*hi#bu6uqPOj;*sRQ"
    b">&z+$-LYb6*b+dmAzir*{44odH&+00_a<p-)pb1lD+RT<O&r;Y?Mw7X{YC6W@Mm4K*utgDz%V2LcX<l-QtbWfvo&yTz&%2ZsUZ+U"
    b"vc^rqi2)<FBY(RFlz}j1qBi`2VVLbe+lp(i;<j&FV3pu<O<ap06@a;k7YP$D6umkbplAgVDZ!&XThEGc0o8XBz5Y?R2`VIsw%&II"
    b"5@%ISG!rU29POf7)5DqS(P?cJv=N>Wt%O*)&i@Rhi6NL_E>=_s_1Nu2BS;P*l9r4Rpb#M?B$bfBUzN=RO5^S+mA=z!$cnT#&3c$K"
    b"lWAT#*D)cv$_R;m@j59422Sk7;aYHY5yW;|G3?%3(Exr=G)WqNlO`Lj3S7l8JhW&nZ1<Wvir{M_>1rd0vyFo1sKH-+k=(}{CMq1f"
    b"Z(D$S!C45*;A-l+vR)h9T4_GcjtTuHbg^agP6*xOGR^C<GU1PpK_{Iy!xYlr(lCtTW_?KR{c>&u_7<a<OZS?_^T;~@JY<zc;jTT#"
    b"*LTe~Le#kJwtwDjjb-JBCul_QN(f;C5Jvw2P)h*<6ay3h000O8001EXv7?wh(f|Me9033T6951J0000000000fB^si003-hV`Xl0"
    b"Wpgi1PgF@mMJ{xBbWlqH0u%!j000080000X0DSd#W>7Bx085Dg02crN00000000000Du7l0RRAOX=7z>b7gZcPg7GvEk{sHEi*23"
    b"cyv%p0Rj{Q6aWAK2mk;8Apirb5#?qP003<|0015U0000000000004jih%f*EbY*jNb1!dmb7L_wGB0CqZE#_7WnW@%VRB?HaCuNm"
    b"0Rj{Q6aWAK2mk;8Apopew6Jsn001lm001Wd0000000000004jiDnbANbY*jNb1!dmb7L_wGB0RkY+rSBX>4C;WNm3LOi4pUPE$oK"
    b"O-WQxO928D0~7!N00;m803iU-0yI-01pojn6951!00000000000001h0pmmf0CZ(@baO9nb8}-cGBPh{WNcq`bZKl~Xk=|^FLZ5W"
    b"b6;a<VQy|^Y%X(lP)h*<6ay3h000O8001EXJZ}B{xdZ?Jb`AglApigX0000000000fB{WP004Alb98erZ*y~FF)}hQX<}t~Ut(`>"
    b"bYF0CZ(?OGV{mX#O928D0~7!N00;m803iUaFxroG0RRBx0ssIY00000000000001h0Yy&$0CZ(@baO9nb8}-cGBPh|WNc+$WMyJ?"
    b"XJ2M%W^XQYc2G+J0u%!j000080000X0Gq|xBS04b0Ip8}02%-Q00000000000DuAbPyhgQWpi|MFK=^mV=*!^FKlUcWnXP&Zgnnj"
    b"c~DCM0u%!j000080000X0IFrt!tenA0AU0G02=@R00000000000Du8-XaE3oWpi|MFK=^mV=*!^FK=^XUu|V=Z*qAqb9PWm0Rj{Q"
    b"6aWAK2mk;8ApqS@flB`r007=k0018V0000000000004jinQ8z4bY*jNb1!dmb7L_wGB0m)b7L_wGGAkFb7^fZV{mX#O928D0~7!N"
    b"00;m803iSjWNE)33jhG*Bme*&00000000000001h0o8v10CZ(@baO9nb8}-cGBPi3b8}-cGBRIdZ*ysFE^~HJO928D0~7!N00;m8"
    b"03iT6Htnr@0ssJ)2LJ#b00000000000001h0WpgJ0CZ(@baO9nb8}-cGBPi3b8}-cGBRInWo>VAc`j&BO928D0~7!N00;m803iUG"
    b"BJCg13jhGk9{>Oz00000000000001h0qBhY0CZ(@baO9nb8}-cGBPi5bzy92W_e#@Z*ysFE^v8JO928D0~7!N00;m803iT(_F<e1"
    b"8vp<fP5=NJ00000000000001h0ri;x0CZ(@baO9nb8}-cGBPi6b#7l{Z*ysFE^v8JO928D0~7!N00;m803iS}1*a(X2LJ$N5dZ)r"
    b"00000000000001h0Xek*0CZ(@baO9nb8}-cGBPi6b#7m2Vr6(=VsCGBUvP47Vr4FHc~DCM0u%!j000080000X0Q^vC26F`f0Fw&<"
    b"02=@R00000000000Du8;y#N4oWpi|MFK=^mV=*!^FLPsIa&%v9X>w&QaCuNm0Rj{Q6aWAK2mk;8ApqvPjVEgc005K~001KZ00000"
    b"00000004ji9m4<sbY*jNb1!dmb7L_wGB0#xb97&0Z*6d4a%Ep)Z((v|E^v8JO928D0~7!N00;m803iV6Kze;Z2LJ$P761Sw00000"
    b"000000001h0m;b#0CZ(@baO9nb8}-cGBPi8Wpi|2b98TGYhPw*a&32Ea%C=Xc~DCM0u%!j000080000X0A&VbH^~G5074D`0672v"
    b"00000000000Du8Y(EtE+Wpi|MFLr5UWp7_;Zggd5a$$63WM6W0Y%gJKbaQ!bV{&0_Uu<b^Wny(^Ut(owVRmV6axQarP)h*<6ay3h"
    b"000O8001EXDf5{8JqiE-q!$1HDgXcg0000000000fB|dP004Alb98erc4=f~Z(nI{bY*99VRU6=UvhM8FLHHmUvqSCV{0)oGA?j="
    b"P)h*<6ay3h000O8001EXXI%V<*Z}|lhywrsApigX0000000000fC2E}004Alb98erc4=f~Z(nkBY%gqZZC`D5Y;<33Z)9a`E^~HJ"
    b"O928D0~7!N00;m803iSnk3XTXNC5!I3<Llj00000000000001h0SDs%0CaC}Y;!MeWp8hDb7Nm}X>((CUt(o$V`wgLd3R7t0Rj{Q"
    b"6aWAK2mk;8Apkir>InP=008t50015U0000000000004ji@+$%Wc42I3WMOn^Z*DJkF)}hQV{db5ZC_z_F)nIzZ*EXa0Rj{Q6aWAK"
    b"2mo|?c3tj%4mF_<0018^0012T0000000000004jiDl!59bY*jNb1!dmb7L_wGB0Lfb97&GWpi_BZ*DGdc~DCM0u%!j000080E41-"
    b"T|;{{PGtZ903ZPX0384T00000000000Du7oLIMDEWpi|MFK=^mV=*!^FLGsca&KQ^VPt1zE@)+VP)h*<6ay3h000O8Bcyg+h(NQE"
    b"9R~maeh~lwAOHXW0000000000fB~jL0swSnb98erZ*y~FF)}hQb7Ws>ZgX^DY;0k4X>V>WaCuNm0Rj{Q6aWAK2mm9bc3oH^Xc{5~"
    b"006-Y000{R0000000000004ji0ZIY@bZ>8Lb1!3PWn*h!b#P>1bY)*@ZDD6+E^v8JO9ci10000R02=@|2mk<FPXYh{00"
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def new_report(root, label):
    directory = root / label
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return directory / f"{stamp}-{uuid4().hex[:8]}"


@contextmanager
def cache_lock(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / "preparation.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0, os.SEEK_END)
            if not lock.tell():
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            lock_fn = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            unlock_fn = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            lock_fn = lambda: fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            unlock_fn = lambda: fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        deadline = time.monotonic() + 600
        while True:
            try:
                lock_fn()
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Une autre instance prépare les dépendances depuis plus de 10 minutes.")
                time.sleep(0.25)
        try:
            yield
        finally:
            unlock_fn()


def runtime_path(root):
    root.mkdir(parents=True, exist_ok=True)
    if os.name != "nt" or (root.as_posix().isascii() and not any(c.isspace() for c in str(root))):
        return root
    import ctypes

    result = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetShortPathNameW(str(root), result, len(result))
    if 0 < size < len(result) and result.value.isascii() and not any(c.isspace() for c in result.value):
        return Path(result.value)
    raise ValueError("Le cache MSYS2 exige un chemin ASCII sans espace. Choisis un dossier avec --cache.")


def unpack_payload(destination):
    content = b85decode(PAYLOAD)
    if hashlib.sha256(content).hexdigest() != PAYLOAD_SHA256:
        raise ValueError("Le fichier NeoOSSC est incomplet ou altéré.")
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(content)) as bundle:
        for member in bundle.infolist():
            name = Path(member.filename)
            if name.is_absolute() or ".." in name.parts or member.is_dir():
                raise ValueError("Nom inattendu dans les sources intégrées.")
            target = destination / name
            data = bundle.read(member)
            if target.is_file() and target.read_bytes() == data:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            candidate = target.with_name(target.name + ".pending")
            candidate.write_bytes(data)
            candidate.replace(target)


def presence(**checks):
    return {component: "present" if exists else "missing" for component, exists in checks.items()}


class Progress:
    def __init__(self, notify, roms, *, stop=None, components=None, fast=False):
        self.notify = notify
        self.components = components or (lambda _: None)
        self.stop = stop
        self.total = (2 if fast else 4 + (os.name == "nt")) + bool(roms)
        self.index = 0

    def step(self, title, parts):
        if self.stop is not None and self.stop.is_set():
            raise InterruptedError("Arrêt demandé")
        self.index += 1
        self.title, self.parts = title, parts

    def update(self, part, message, percent=None):
        step_percent = (part * 100 + (percent or 0)) // self.parts
        overall = ((self.index - 1) * 100 + step_percent) // self.total
        detail = "—" if percent is None else f"{percent} %"
        self.notify(f"Étape {self.index}/{self.total} · {overall} % global · {self.title} ({step_percent} %)\n"
                    f"Sous-étape {part + 1}/{self.parts} · {detail} · {message}")

    @contextmanager
    def installing(self, *names):
        self.components(dict.fromkeys(names, "installing"))
        try:
            yield
        except BaseException:
            self.components(dict.fromkeys(names, "missing"))
            raise
        else:
            self.components(dict.fromkeys(names, "present"))


def download(url, target, size, checksum, progress):
    progress(f"Vérification de {target.name}")
    if target.is_file() and target.stat().st_size == size and digest(target) == checksum:
        progress(f"Fichier vérifié dans le cache · {target.name}", 100)
        return target
    label = f"Téléchargement de {target.name}"
    progress(label, 0)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".pending")
    total = 0
    hashed = hashlib.sha256()
    try:
        request = Request(url, headers={"User-Agent": f"NeoOSSC/{VERSION}"})
        with urlopen(request, timeout=60) as response, temporary.open("wb") as out:
            for block in iter(lambda: response.read(1024 * 1024), b""):
                total += len(block)
                if total > size:
                    raise ValueError(f"Fichier trop grand pour {target.name}.")
                hashed.update(block)
                out.write(block)
                progress(label, min(99, total * 100 // size))
        if total != size or hashed.hexdigest() != checksum:
            raise ValueError(f"Taille ou SHA-256 inattendu pour {target.name}.")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    progress(f"Téléchargement vérifié · {target.name}", 100)
    return target


def command(args, log, timeout=900, *, env=None, allow_failure=False):
    with log.open("a", encoding="utf-8") as stream:
        stream.write("\n" + subprocess.list2cmdline([str(arg) for arg in args]) + "\n")
        stream.flush()
        result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                                env=env, timeout=timeout, creationflags=FLAGS)
    if result.returncode and not allow_failure:
        raise RuntimeError(f"Étape en échec ({result.returncode}). Journal {log}")
    return result.returncode


def msys_has_files(root, files):
    try:
        return all((root / name).is_file() for name in files)
    except OSError:
        return False


def msys_locations(cache):
    external = Path(os.environ.get("NEOOSSC_MSYS2_ROOT") or "C:/msys64")
    toolchains = cache / "toolchains"
    return external, [*sorted(toolchains.glob("msys2-*/msys64")), cache / "msys64"]


def msys_components(root):
    return {"msys2": msys_has_files(root, MSYS_BASE),
            **{name: msys_has_files(root, files) for name, files in TOOL_FILES.items()}}


def msys_environment(root):
    paths = [str(root / "ucrt64/bin"), str(root / "usr/bin"), *os.environ.get("PATH", "").split(os.pathsep)]
    return {"NEOOSSC_MSYS2_ROOT": str(root), "MSYSTEM": "UCRT64",
            "PATH": os.pathsep.join(dict.fromkeys(paths)),
            "VERILATOR_ROOT": (root / "ucrt64/share/verilator").as_posix()}


def msys_probe(root, query, log, env):
    if not msys_has_files(root, MSYS_BASE):
        return False
    try:
        return command([str(root / MSYS_BASH), "--noprofile", "--norc", "-c", f"exec /usr/bin/pacman {query}"],
                       log, env=env, timeout=30, allow_failure=True) == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def msys_can_resume(root, log, env):
    if not msys_probe(root, "-Q bash pacman", log, env):
        return False
    try:
        for directory in ("etc", "usr/bin", "ucrt64", "var/lib/pacman", "var/cache/pacman/pkg"):
            with tempfile.NamedTemporaryFile(prefix=".neoossc-", dir=root / directory):
                pass
    except OSError:
        return False
    return True


def extract_msys(cache, toolchains, log, progress):
    installer = download(MSYS_URL, cache / "downloads/msys2-20261120.sfx.exe",
                         MSYS_SIZE, MSYS_SHA256, partial(progress.update, 0))
    progress.update(1, "Extraction de MSYS2 dans un dossier vierge")
    toolchains.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="msys-extract-", dir=toolchains, ignore_cleanup_errors=True) as stage:
        command([str(installer), "-y", f"-o{stage}"], log, timeout=240)
        extracted = Path(stage) / "msys64"
        if not msys_has_files(extracted, MSYS_BASE):
            raise RuntimeError(f"Archive MSYS2 extraite sans les outils de base. Journal {log}")
        root = Path(tempfile.mkdtemp(prefix="msys2-", dir=toolchains)) / "msys64"
        extracted.rename(root)
    return root


def provision_msys(root, log, env, progress):
    prefix = [str(root / MSYS_BASH), "-lc"]
    upgrade = "exec /usr/bin/pacman -Syu --noconfirm --color never"
    install = f"exec /usr/bin/pacman -S --needed --noconfirm --color never {MSYS_PACKAGES}"
    progress.update(2, "Initialisation de MSYS2")
    command([*prefix, ":"], log, env=env)

    # MSYS2 may close its processes after updating the core packages.
    progress.update(3, "Mise à jour de MSYS2 (1/2)", 0)
    command([*prefix, upgrade], log, env=env, allow_failure=True)
    progress.update(3, "Mise à jour de MSYS2 (2/2)", 50)
    if command([*prefix, upgrade], log, env=env, allow_failure=True):
        progress.update(3, "Nouvelle tentative de mise à jour de MSYS2", 50)
        command([*prefix, upgrade + " --disable-download-timeout"], log, env=env)

    progress.update(4, "Installation du compilateur natif et de Verilator")
    if command([*prefix, install], log, env=env, allow_failure=True):
        progress.update(4, "Reprise des téléchargements MSYS2 et de l’installation")
        command([*prefix, install + " --disable-download-timeout"], log, env=env)
    if not msys_has_files(root, MSYS_TOOLS) or not msys_probe(root, f"-Q {MSYS_PACKAGES}", log, env):
        raise RuntimeError(f"Installation UCRT64 incomplète. Journal {log}")


def is_windows_11():
    if os.name != "nt":
        return False
    version = sys.getwindowsversion()
    return version.build >= 22000 and version.product_type == 1


def ensure_windows_toolchain(cache, progress):
    progress.step("Chaîne de compilation Windows", 6)
    progress.update(0, "Recherche de MSYS2 UCRT64")
    if not is_windows_11() or platform.machine().upper() not in ("AMD64", "X86_64"):
        raise RuntimeError("Windows 11 x64 est requis pour cette distribution MSYS2 UCRT64.")
    existing, candidates = msys_locations(cache)
    log = cache / "installation.log"
    env = {**os.environ, "MSYSTEM": "UCRT64", "CHERE_INVOKING": "yes"}
    if msys_has_files(existing, MSYS_TOOLS) and msys_probe(existing, "--version", log, env):
        root = existing
    else:
        root = next((path for path in candidates if msys_has_files(path, MSYS_TOOLS)
                     and msys_probe(path, f"-Q {MSYS_PACKAGES}", log, env)), None)
        if root is None:
            root = next((path for path in candidates if msys_can_resume(path, log, env)), None)
            if root is None:
                progress.components(presence(**dict.fromkeys(TOOL_FILES, False)))
                with progress.installing("msys2"):
                    root = extract_msys(cache, cache / "toolchains", log, progress)
            else:
                progress.update(1, "Reprise de l’installation MSYS2 existante")
            checks = msys_components(root)
            progress.components(presence(**checks))
            missing = [name for name, installed in checks.items() if not installed]
            try:
                with progress.installing("msys2", *missing):
                    provision_msys(root, log, env, progress)
            finally:
                progress.components(presence(**msys_components(root)))
    os.environ.update(msys_environment(root))
    progress.components(presence(**msys_components(root)))
    progress.update(5, "Chaîne UCRT64 prête", 100)


def ensure_upstream(cache, override, progress):
    from run_ibex_boot_probe import read_fileset

    progress.step("Sources OSSC v1.22", 2)
    target = override or cache / "ossc-v122"
    if override is None and not target.is_dir():
        progress.update(0, "Récupération du RTL et des sous-modules Ibex")
        with progress.installing("rtl"), tempfile.TemporaryDirectory(prefix="git-", dir=cache) as temporary:
            clone = Path(temporary) / "tree"
            command(["git", "-c", "core.autocrlf=false", "-c", "url.https://github.com/.insteadOf=git@github.com:",
                     "clone", "--branch", "v1.22", "--depth", "1",
                     "--recurse-submodules", UPSTREAM_URL, clone.as_posix()], cache / "installation.log")
            progress.update(1, "Vérification des sources téléchargées")
            read_fileset(clone)
            clone.rename(target)
    else:
        progress.update(1, "Vérification des sources locales")
        try:
            read_fileset(target)
        except (OSError, ValueError, subprocess.SubprocessError):
            progress.components(presence(rtl=False))
            raise
        progress.components(presence(rtl=True))
    progress.update(1, "Sources OSSC prêtes", 100)
    return target


def official_image_present(path, name):
    size, checksum = FIRMWARE[name]
    try:
        return path.stat().st_size == size and digest(path) == checksum
    except OSError:
        return False


def ensure_roms(cache, override, names, progress):
    directory = override or cache / "firmwares"
    progress.step("Images officielles 1.22-aud", len(names))
    for index, name in enumerate(names):
        size, checksum = FIRMWARE[name]
        path = directory / name
        key = path.suffix[1:]
        if override is None:
            def show_download(message, percent=None):
                if percent == 0:
                    progress.components({key: "installing"})
                progress.update(index, message, percent)

            try:
                download(FIRMWARE_RELEASE + name, path, size, checksum, show_download)
            except (OSError, ValueError):
                progress.components(presence(**{key: False}))
                raise
        else:
            progress.update(index, f"Vérification de l’image locale {name}")
            if not official_image_present(path, name):
                progress.components(presence(**{key: False}))
                raise ValueError(f"Le firmware officiel {name} est absent ou altéré dans {directory}.")
            progress.update(index, f"Image locale vérifiée · {name}", 100)
        progress.components(presence(**{key: True}))
    return directory


def version_output(args, *, env=None):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT, timeout=30,
                                   creationflags=FLAGS, env=env).strip()


def native_versions(msys_root=None):
    from run_cosim import verilator_command

    if msys_root is None:
        gcc, verilator, env = "g++", verilator_command(), None
    else:
        gcc = str(msys_root / TOOL_FILES["g++"][0])
        verilator = [str(msys_root / TOOL_FILES["perl"][0]), (msys_root / TOOL_FILES["verilator"][0]).as_posix()]
        env = {**os.environ, **msys_environment(msys_root)}
    gcc_version = version_output([gcc, "--version"], env=env).partition("\n")[0]
    return gcc_version, version_output([*verilator, "--version"], env=env)


def engine_binary(cache, compiler, verilator):
    cpu = os.environ.get("PROCESSOR_IDENTIFIER", platform.processor())
    inputs = (RTL_SOURCE_ID, UPSTREAM_COMMIT, platform.machine(), cpu, compiler, verilator)
    key = hashlib.sha256("\n".join(inputs).encode()).hexdigest()[:18]
    binary_name = "Vossc122_cosim.exe" if os.name == "nt" else "Vossc122_cosim"
    return cache / "engines" / key / "obj" / binary_name


def engine_available(binary):
    return binary.is_file() and (binary.parents[1] / "osd_font.mem").is_file()


def ensure_engine(cache, upstream, progress):
    from run_cosim import build_model

    progress.step("Moteur natif", 5)
    progress.update(0, "Vérification du compilateur, de Verilator et du cache")
    compiler, verilator = native_versions()
    binary = engine_binary(cache, compiler, verilator)
    target = binary.parents[1]
    root = target.parent
    root.mkdir(exist_ok=True)
    if engine_available(binary):
        progress.components(presence(engine=True))
        progress.update(4, "Moteur natif déjà compilé · cache réutilisé", 100)
        return binary, compiler, verilator
    log = cache / "compilation.log"
    with progress.installing("engine"), tempfile.TemporaryDirectory(prefix="build-", dir=root) as staging:
        temporary = Path(staging) / "model"
        temporary.mkdir()
        try:
            build_model(upstream, temporary, log, progress=progress.update)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Délai de compilation dépassé. Journal {log}") from exc
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f"Compilation en échec ({exc.returncode}). Journal {log}") from exc
        if target.exists():
            # The prior incomplete build has no usable simulator.
            target.rename(root / f"{target.name}-incomplet-{uuid4().hex[:8]}")
        temporary.rename(target)
    progress.update(4, "Moteur natif compilé", 100)
    return binary, compiler, verilator


def component_inventory(args, firmware=None, *, check_engine=True):
    from run_cosim import verilator_command
    from run_ibex_boot_probe import SOURCE_COMMITS

    root = None
    if os.name == "nt":
        external, managed = msys_locations(args.cache)
        roots = [external, *managed]
        root = next((path for path in roots if msys_has_files(path, MSYS_BASE + MSYS_TOOLS)), None)
        if root is None:
            root = next((path for path in managed if msys_has_files(path, MSYS_BASE)), args.cache / "msys64")
        checks = msys_components(root)
    else:
        executables = {name: name for name in TOOL_FILES}
        verilator = verilator_command()
        executables["verilator"] = verilator[0] if verilator else "verilator"
        checks = {name: shutil.which(executable) is not None for name, executable in executables.items()}

    upstream = args.upstream or args.cache / "ossc-v122"
    try:
        checks["rtl"] = ((upstream / "ip/ibex_qsys/ibex_hw.tcl").is_file()
                         and all((upstream / path / ".git").exists() for path in SOURCE_COMMITS))
    except OSError:
        checks["rtl"] = False
    directory = args.assets or args.cache / "firmwares"
    for name in FIRMWARE:
        path = directory / name
        selected = firmware is not None and firmware.suffix.lower() == path.suffix
        checks[path.suffix[1:]] = (msys_has_files(firmware.parent, (firmware.name,)) if selected
                                    else official_image_present(path, name))

    if check_engine:
        checks["engine"] = False
        try:
            if checks["g++"] and checks["verilator"] and any((args.cache / "engines").glob("*/obj/Vossc122_cosim*")):
                checks["engine"] = engine_available(engine_binary(args.cache, *native_versions(root)))
        except (OSError, subprocess.SubprocessError):
            pass
    wheel = unicorn_wheel()
    checks["fast"] = bool(wheel and unicorn_installed(args.cache / "unicorn" / wheel[2][:12], wheel[3]))
    return presence(**checks)


def prepare(args, progress, *, roms=()):
    cache = args.cache
    progress.step("Préparation", 1)
    progress.update(0, "Attente du verrou du cache")
    with cache_lock(cache):
        progress.update(0, "Cache disponible", 100)
        if os.name == "nt":
            ensure_windows_toolchain(cache, progress)
        upstream = ensure_upstream(cache, args.upstream, progress)
        assets = ensure_roms(cache, args.assets, roms, progress) if roms else None
        executable, compiler, verilator = ensure_engine(cache, upstream, progress)
    return SimpleNamespace(upstream=upstream, assets=assets, executable=executable,
                           compiler=compiler, verilator=verilator)


def unicorn_wheel():
    if (platform.machine().lower() in ("amd64", "x86_64") and sys.maxsize > 2**32
            and platform.python_implementation() == "CPython"):
        return UNICORN_WHEELS.get(sys.platform)
    return None


def unicorn_installed(path, library):
    return msys_has_files(path, ("unicorn/__init__.py", f"unicorn/lib/{library}"))


def prepare_fast(args, progress, *, roms):
    wheel = unicorn_wheel()
    if wheel is None:
        raise RuntimeError("Le moteur rapide requiert CPython x64 sous Windows ou Linux.")
    url, size, checksum, library = wheel
    parent = args.cache / "unicorn"
    target = parent / checksum[:12]
    progress.step("Moteur rapide", 1)
    with cache_lock(args.cache):
        if not unicorn_installed(target, library):
            with progress.installing("fast"):
                name = url.rsplit("/", 1)[-1]
                archive = download(url, args.cache / "downloads" / name, size, checksum, partial(progress.update, 0))
                parent.mkdir(exist_ok=True)
                with tempfile.TemporaryDirectory(prefix="extract-", dir=parent) as staging:
                    source = Path(staging) / "wheel"
                    with zipfile.ZipFile(archive) as wheel_zip:
                        wheel_zip.extractall(source)
                    if not unicorn_installed(source, library):
                        raise RuntimeError("Archive Unicorn incomplète.")
                    if target.exists():
                        target.rename(Path(staging) / "old")
                    source.rename(target)
        progress.components(presence(fast=True))
        progress.update(0, "Traduction RISC-V disponible", 100)
        assets = ensure_roms(args.cache, args.assets, roms, progress) if roms else None
    if str(target) not in sys.path:
        sys.path.insert(0, str(target))
    return assets


def benchmark_fast(args, notify, *, components=None):
    from fast_session import FPS, FastMenuCheck, run_fast

    name = f"ossc_1.22-aud.{args.test_rapide}"
    roms = (name,)
    progress = Progress(notify, roms, components=components, fast=True)
    assets = prepare_fast(args, progress, roms=roms)
    progress.step("Banc rapide", 1)
    progress.update(0, f"Mesure sur {args.duree} secondes")
    directory = new_report(args.cache, "recettes-rapides")
    directory.mkdir()
    controls = FastMenuCheck()
    controls.pace = not args.sans_limite
    report = run_fast(assets / name, controls, directory, frames=args.duree * FPS)
    report["menu_steps"] = controls.visited
    report["menu_pass"] = len(controls.visited) == len(controls.steps)
    report["speed_pass"] = report["speed_ratio"] >= .99
    path = directory / "performance.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    status = 0 if report["menu_pass"] and report["speed_pass"] else 2
    if status == 0:
        progress.update(0, "Cadence et menus vérifiés", 100)
    return status, report, path


def verify_installation_file(args, firmware, pcb, installed):
    from sd_installation import inspect_installation

    result = inspect_installation(firmware, pcb, installed)
    directory = new_report(args.cache, "diagnostics-installation")
    directory.mkdir()
    report = directory / "installation.json"
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result, report


def verify_firmware(args, firmware, notify, *, components=None):
    from fast_session import FPS, FirmwareBootCheck, firmware_model, run_fast
    from sd_installation import inspect_installation

    model = firmware_model()
    directory = new_report(args.cache, "diagnostics-firmware")
    directory.mkdir()
    path = directory / "diagnostic.json"
    progress = Progress(notify, () if firmware else ("ossc_1.22-aud.bin",), components=components, fast=True)
    result = {"status": "rejected", "stage": "format-integrity", "message": ""}
    try:
        if firmware is None:
            progress.step("Image officielle", 1)
            assets = ensure_roms(args.cache, args.assets, ("ossc_1.22-aud.bin",), progress)
            firmware = assets / "ossc_1.22-aud.bin"
        result["filename"] = firmware.name
        result["sd_installation"] = inspect_installation(
            firmware, getattr(args, "pcb", "classic-1.8"), getattr(args, "firmware_installe", "1.22")
        )
        cpu = model["load_ossc122_cpu"](firmware, timer_scale=model["FW122_GUI_TIMER_SCALE"],
                                         allow_custom_update=True)
        result["image"] = cpu.image_info
        if cpu.image_info.get("simulation_only") and not getattr(args, "banc_cpu", False):
            raise ValueError("Ce fichier contient le CPU seul. Choisir une image de mise à jour complète.")
        result["stage"] = "execution-environment"
        prepare_fast(args, progress, roms=())
        result["stage"] = "guest-boot-menu"
        progress.step("Contrôle du firmware", 1)
        progress.update(0, "Test du démarrage, du LCD et du menu")
        controls = FirmwareBootCheck()
        run_fast(firmware, controls, directory, frames=5 * FPS, cpu_image=cpu)
        result.update(lcd_demarrage=controls.boot_lcd, lcd_menu=controls.menu_lcd, lcd_final=cpu.bus.lcd.lines())
        if controls.boot_lcd is None:
            result["message"] = "Aucun écran de démarrage OSSC reconnu en 5 secondes simulées."
        elif controls.menu_lcd is None:
            result["message"] = "Démarrage reconnu, mais la commande Menu n’a pas activé l’OSD."
        else:
            result.update(status="pass", message="Image conforme au simulateur. Démarrage et menu confirmés.")
            progress.update(0, "Contrôle terminé", 100)
    except (model["FirmwareError"], model["RiscvFault"], OSError, RuntimeError, ValueError) as exc:
        result["message"] = str(exc)
        if result["stage"] == "guest-boot-menu":
            result["lcd_final"] = cpu.bus.lcd.lines()
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result, path


def benchmark(args, notify, *, components=None):
    from qualify_cosim import qualify

    if components is not None:
        components(component_inventory(args, check_engine=False))
    progress = Progress(notify, FIRMWARE, components=components)
    ready = prepare(args, progress, roms=FIRMWARE)
    directory = new_report(args.cache, "recettes")
    settings = SimpleNamespace(upstream=ready.upstream, assets=ready.assets, directory=directory,
                               board_capture=args.board_capture, tmds=args.tmds, tvp=args.tvp,
                               simulation_only=True)
    progress.step("Banc de test", 6 + bool(args.board_capture))
    status = qualify(settings, cached_executable=ready.executable, progress=progress.update)
    report = directory / "acceptance.json"
    result = json.loads(report.read_text(encoding="utf-8"))
    windows_build = sys.getwindowsversion().build if os.name == "nt" else None
    result.update({"release": VERSION, "windows_build": windows_build, "compiler": ready.compiler,
                   "verilator": ready.verilator, "emulator_executable_cache": str(ready.executable),
                   "windows_11_functional_status": ("PASS" if status == 0 else "FAIL") if is_windows_11() else "NOT_RUN"})
    report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if status == 0:
        progress.update(5 + bool(args.board_capture), "Rapport écrit", 100)
    return status, result, report


def component_panel(parent):
    import tkinter as tk
    from tkinter import ttk

    styles = {"present": ("#20834c", "Présent"), "missing": ("#bf3f46", "Absent"),
              "installing": ("#d77b16", "En cours"), "checking": ("#78828e", "Vérification…")}
    frame = ttk.LabelFrame(parent, text="Composants", padding=(8, 4, 8, 6))
    frame.pack(fill="x", pady=(10, 0))
    frame.columnconfigure(0, weight=1)
    ttk.Label(frame, text="État").grid(row=0, column=1, columnspan=2)
    ttk.Label(frame, text="Actif").grid(row=0, column=3, padx=(7, 0))
    rows = {}
    inactive = "#536158"
    active = set()
    for component, name in COMPONENTS.items():
        if component == "msys2" and os.name != "nt":
            continue
        index = len(rows) + 1
        color, caption = styles["checking"]
        ttk.Label(frame, text=name).grid(row=index, column=0, sticky="w", padx=(0, 6))
        square = tk.Frame(frame, width=8, height=8, background=color)
        square.grid(row=index, column=1, padx=(0, 4), pady=3)
        label = ttk.Label(frame, text=caption, width=12)
        label.grid(row=index, column=2, sticky="w")
        activity = tk.Frame(frame, width=8, height=8, background=inactive)
        activity.grid(row=index, column=3, padx=(7, 0))
        rows[component] = square, label, activity

    def show(states, active_components=()):
        nonlocal active
        for component, state in states.items():
            if component in rows:
                square, label, _ = rows[component]
                color, caption = styles[state]
                square.configure(background=color)
                label.configure(text=caption)
        current = set(active_components) & rows.keys()
        for component in active ^ current:
            rows[component][2].configure(background="#36c861" if component in current else inactive)
        active = current

    return show


def gui(args):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    from fast_session import firmware_model
    from live_menu import SessionPanel, help_marker
    from run_cosim import run_scenario

    window = tk.Tk()
    window.title("NeoOSSC · OSSC Classic PCB 1.8.x")
    width = min(1120, window.winfo_screenwidth() - 48)
    height = min(720, window.winfo_screenheight() - 96)
    window.geometry(f"{width}x{height}")
    bar = ttk.Frame(window, padding=(12, 12, 12, 3))
    bar.pack(fill="x")
    selected = tk.StringVar(value="Firmware officiel 1.22-aud · téléchargement à la demande")
    ttk.Label(bar, textvariable=selected, width=1).pack(side="left", fill="x", expand=True)
    fast_mode = "Rapide · signal RGBS"
    rtl_mode = "Précis · co-simulation RTL"
    modes = (fast_mode, rtl_mode) if unicorn_wheel() else (rtl_mode,)
    mode = tk.StringVar(value=modes[0])
    mode_group = ttk.Frame(bar)
    mode_group.pack(side="left", padx=4)
    mode_picker = ttk.Combobox(mode_group, textvariable=mode, values=modes, width=25, state="readonly")
    mode_picker.pack(side="left")
    help_marker(mode_group, "Rapide exécute le firmware avec un signal RGBS et des périphériques simulés. "
                           "Précis simule aussi les cycles du circuit FPGA et sa sortie vidéo.")
    current = None
    test_events = SimpleQueue()
    component_events = SimpleQueue()
    component_revision = 0
    refresh_pending = False
    running_test = False

    def component_reporter():
        nonlocal component_revision
        component_revision += 1
        revision = component_revision
        return lambda states: component_events.put((revision, states))

    def update_preview_mode(*_):
        fast = mode.get() == fast_mode
        if panel.controls is None and panel.fast_preview != fast:
            panel.set_preview_mode(fast)

    def refresh_components():
        report = component_reporter()
        firmware = current
        Thread(target=lambda: report(component_inventory(args, firmware)), daemon=True).start()

    def select_rom():
        nonlocal current, refresh_pending
        name = filedialog.askopenfilename(parent=window, title="Choisir le firmware OSSC",
                                          filetypes=[("OSSC BIN/JIC", ("*.bin", "*.jic")), ("Tous", "*")])
        if name:
            path = Path(name)
            model = firmware_model()
            try:
                image = model["load_ossc122_cpu"](path, allow_custom_update=True).image_info
            except (model["FirmwareError"], OSError) as exc:
                messagebox.showerror("Choisir la ROM", str(exc), parent=window)
                return
            simulation_only = image.get("simulation_only", False)
            if simulation_only and not args.banc_cpu:
                messagebox.showerror("Choisir la ROM", "Choisir une image de mise à jour complète ; "
                                     "ce fichier contient seulement le programme CPU.", parent=window)
                return
            fast_only = simulation_only or image.get("custom_update", False)
            if fast_only and fast_mode not in modes:
                messagebox.showerror("Choisir la ROM", "Ce firmware requiert CPython x64 pour vérifier son programme CPU.",
                                     parent=window)
                return
            current = path
            mode_picker.configure(values=(fast_mode,) if fast_only else modes)
            if fast_only:
                mode.set(fast_mode)
            selected.set(f"{path.name} · banc CPU" if fast_only else path.name)
            if running_test or panel.controls is not None:
                refresh_pending = True
            else:
                refresh_components()

    def make_runner():
        if running_test:
            return None
        firmware = current
        fast = mode.get() == fast_mode
        panel.refresh_ms = 8 if fast else 30
        panel.set_preview_mode(fast)
        report_components = component_reporter()

        def run(controls):
            roms = ("ossc_1.22-aud.bin",) if firmware is None else ()
            report_components(component_inventory(args, firmware, check_engine=False))
            progress = Progress(partial(controls.notify, "progress"), roms, stop=controls.stop,
                                components=report_components, fast=fast)
            try:
                if fast:
                    assets = prepare_fast(args, progress, roms=roms)
                else:
                    ready = prepare(args, progress, roms=roms)
                    assets = ready.assets
                progress.step("Démarrage du firmware", 1)
            except InterruptedError:
                return 0
            progress.update(0, "Attente du premier affichage LCD")
            image = firmware if firmware is not None else assets / "ossc_1.22-aud.bin"
            output = new_report(args.cache, "sessions-rapides" if fast else "sessions")
            output.mkdir()
            if controls.stop.is_set():
                return 0
            controls.notify("components-active", ("fast" if fast else "engine", image.suffix.lower()[1:]))
            if fast:
                from fast_session import run_fast

                run_fast(image, controls, output)
                return 0
            report = run_scenario(ready.executable, image, output, 0, "av1", 1, controls)
            return 0 if report["pass"] or controls.stop.is_set() else 2

        return run

    def launch_test(verify=False):
        nonlocal running_test
        if running_test or panel.controls is not None:
            return
        running_test = True
        panel.power.configure(state="disabled")
        test_button.configure(state="disabled")
        verify_button.configure(state="disabled")
        panel.set_status("Préparation du banc de test…", active=True)
        report_components = component_reporter()
        fast = mode.get() == fast_mode
        firmware = current

        def work():
            try:
                def notify(text):
                    test_events.put(("progress", text))

                if verify:
                    diagnostic = verify_firmware(args, firmware, notify, components=report_components)
                    test_events.put(("verified", diagnostic))
                    return
                if fast:
                    settings = SimpleNamespace(**{**vars(args), "test_rapide": "bin", "duree": 60})
                    report = benchmark_fast(settings, notify, components=report_components)
                else:
                    report = benchmark(args, notify, components=report_components)
                test_events.put(("done", report))
            except Exception as exc:
                test_events.put(("error", str(exc)))

        Thread(target=work, daemon=False).start()

    def choose_installation():
        from sd_installation import PCB_OPTIONS

        path = filedialog.askopenfilename(parent=window, title="Contrôler une image de mise à jour",
                                          filetypes=(("Images OSSC", "*.bin *.jic"), ("Tous les fichiers", "*")))
        if not path:
            return
        dialog = tk.Toplevel(window)
        dialog.title("Contrôle installation SD")
        dialog.transient(window)
        dialog.grab_set()
        settings = ttk.Frame(dialog, padding=16)
        settings.pack(fill="both", expand=True)
        ttk.Label(settings, text="Révision de la carte").pack(anchor="w")
        boards = tuple(PCB_OPTIONS)
        pcb = ttk.Combobox(settings, values=tuple(PCB_OPTIONS.values()), state="readonly", width=38)
        pcb.current(boards.index("classic-1.8"))
        pcb.pack(fill="x", pady=(3, 10))
        ttk.Label(settings, text="Firmware actuellement installé").pack(anchor="w")
        installed = ttk.Entry(settings)
        installed.insert(0, "1.22")
        installed.pack(fill="x", pady=(3, 10))

        def check():
            choice, version = boards[pcb.current()], installed.get()
            dialog.destroy()
            result, report = verify_installation_file(args, Path(path), choice, version)
            display = {"compatible": messagebox.showinfo, "blocked": messagebox.showerror,
                       "unqualified": messagebox.showwarning}[result["status"]]
            display("Contrôle installation SD", f"{result['message']}\n\n{report}", parent=window)

        ttk.Button(settings, text="Vérifier", command=check).pack(anchor="e")
        dialog.bind("<Return>", lambda _event: check())
        dialog.bind("<Escape>", lambda _event: dialog.destroy())

    def check_test():
        nonlocal running_test, refresh_pending
        states = {}
        while True:
            try:
                revision, changes = component_events.get_nowait()
            except Empty:
                break
            if revision == component_revision:
                states.update(changes)
        show_components(states, panel.active_components)
        while True:
            try:
                kind, value = test_events.get_nowait()
            except Empty:
                break
            if kind == "progress":
                panel.set_status(value, active=True)
                continue
            running_test = False
            refresh_pending |= current is not None
            panel.power.configure(state="normal")
            test_button.configure(state="normal")
            if kind == "verified":
                result, report = value
                message = result["message"]
                passed = result["status"] == "pass"
                panel.set_status("Simulation validée" if passed else "Simulation non validée")
                show_message = messagebox.showinfo if passed else messagebox.showerror
                installation = result.get("sd_installation", {}).get("message", "Contrôle SD indisponible.")
                show_message("Diagnostic firmware", f"{message}\n\n{installation}\n\n{report}", parent=window)
            elif kind == "error":
                panel.set_status("Recette interrompue")
                messagebox.showerror("Banc de test", value, parent=window)
            else:
                status, result, report = value
                speed = result.get("speed_ratio", result.get("realtime", {}).get("measured", 0))
                outcome = "Simulation validée" if status == 0 else "Échec fonctionnel"
                completion = "100 % · " if status == 0 else ""
                panel.set_status(f"{completion}{outcome} · Cadence {speed:.2%} du temps réel")
                messagebox.showinfo("Banc de test", f"{outcome}\nCadence mesurée {speed:.2%}\n{report}", parent=window)
        if not running_test:
            test_button.configure(state="disabled" if panel.controls is not None else "normal")
            verify_button.configure(state="normal" if fast_mode in modes and panel.controls is None else "disabled")
            update_preview_mode()
            if refresh_pending and panel.controls is None:
                refresh_pending = False
                refresh_components()
        mode_picker.configure(state="disabled" if running_test or panel.controls is not None else "readonly")
        window.after(120, check_test)

    def toolbar_button(label, action, info):
        group = ttk.Frame(bar)
        group.pack(side="left", padx=4)
        button = ttk.Button(group, text=label, command=action)
        button.pack(side="left")
        help_marker(group, info)
        return button

    toolbar_button("Choisir la ROM", select_rom,
                   "Choisit une image de mise à jour OSSC Classic. Un BIN 1.22 custom "
                   "s’ouvre dans le moteur rapide pour vérifier son programme CPU.")
    test_button = toolbar_button("Banc de test", launch_test,
                                 "Vérifie le firmware officiel et mesure la cadence du moteur sélectionné. "
                                 "Le banc rapide dure environ une minute. Le banc RTL prend plus de temps.")
    verify_button = toolbar_button("Vérifier ROM", lambda: launch_test(verify=True),
                                   "Vérifie le format et l’intégrité du binaire, puis teste son démarrage "
                                   "et l’accès au menu dans le moteur rapide.")
    toolbar_button("Contrôle SD", choose_installation,
                   "Contrôle une image de mise à jour pour un OSSC réel. "
                   "Vérifie la révision de carte et le firmware installé, sans écrire sur la microSD.")
    if os.name == "nt":
        toolbar_button("Rapports", lambda: os.startfile(str(args.cache)),
                       "Ouvre le dossier des journaux de simulation et des rapports de test.")
    panel = SessionPanel(window, make_runner)
    mode.trace_add("write", update_preview_mode)
    update_preview_mode()
    show_components = component_panel(panel.osd.master)
    refresh_components()
    window.protocol("WM_DELETE_WINDOW", lambda: None if running_test else panel.close())
    window.after(120, check_test)
    window.mainloop()
    return panel.result


def main():
    if sys.version_info < (3, 11):
        raise RuntimeError("Python 3.11 ou plus récent est nécessaire.")
    parser = argparse.ArgumentParser(description=__doc__)
    system_cache = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "NeoOSSC11"
    parser.add_argument("--cache", type=Path, default=system_cache)
    parser.add_argument("--upstream", type=Path, help="Dépôt officiel v1.22 déjà disponible")
    parser.add_argument("--assets", type=Path, help="Dossier local des deux firmwares officiels")
    tests = parser.add_mutually_exclusive_group()
    tests.add_argument("--test", action="store_true", help="Exécuter le banc RTL")
    tests.add_argument("--test-rapide", nargs="?", const="bin", choices=("bin", "jic"),
                       help="Vérifier la cadence et les menus du moteur rapide")
    tests.add_argument("--verifier-rom", type=Path, help="Diagnostiquer le conteneur, le démarrage et le menu du firmware")
    tests.add_argument("--verifier-installation", type=Path, help="Contrôler une image destinée à la mise à jour SD")
    parser.add_argument("--pcb", default="classic-1.8",
                        choices=("classic-1.8", "other", "unknown"))
    parser.add_argument("--firmware-installe", default="1.22", help="Version actuellement installée sur la carte")
    parser.add_argument("--banc-cpu", action="store_true", help="Activer les fichiers de test CPU NEOSIM1")
    parser.add_argument("--duree", type=int, default=60, help="Durée du banc rapide, en secondes (60 par défaut)")
    parser.add_argument("--sans-limite", action="store_true",
                        help="Mesurer la capacité maximale de calcul du banc rapide")
    parser.add_argument("--board-capture", nargs=2, type=Path, metavar=("EDGES", "MANIFEST"))
    parser.add_argument("--tmds", type=Path)
    parser.add_argument("--tvp", type=Path)
    parser.add_argument("--extract-sources", type=Path, help="Extraire le code et les licences intégrés")
    args = parser.parse_args()
    if not 5 <= args.duree <= 600:
        parser.error("--duree doit être comprise entre 5 et 600 secondes")
    if args.sans_limite and not args.test_rapide:
        parser.error("--sans-limite exige --test-rapide")
    if (args.tmds or args.tvp) and not args.board_capture:
        parser.error("--tmds et --tvp exigent --board-capture")
    if args.extract_sources:
        unpack_payload(args.extract_sources)
        return 0
    args.cache = runtime_path(args.cache.expanduser().resolve())
    args.upstream = args.upstream.expanduser().resolve() if args.upstream else None
    args.assets = args.assets.expanduser().resolve() if args.assets else None
    runtime = args.cache / f"sources-{PAYLOAD_SHA256[:12]}"
    with cache_lock(runtime):
        unpack_payload(runtime)
    sys.path.insert(0, str(runtime / "tests/ossc122"))
    if args.verifier_installation:
        report, path = verify_installation_file(args, args.verifier_installation, args.pcb, args.firmware_installe)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print(path)
        return 0 if report["status"] == "compatible" else 2
    if args.test or args.test_rapide or args.verifier_rom:
        def progress(text):
            if sys.stdout is not None:
                print(text, flush=True)

        if args.verifier_rom:
            result, report = verify_firmware(args, args.verifier_rom.expanduser().resolve(), progress)
            progress(json.dumps(result, ensure_ascii=False, indent=2))
            progress(str(report))
            return 0 if result["status"] == "pass" else 2
        if args.test_rapide:
            status, result, report = benchmark_fast(args, progress)
            progress(json.dumps(result, indent=2))
            progress(str(report))
            return status
        status, _, report = benchmark(args, progress)
        progress(str(report))
        return status
    return gui(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as failure:
        if sys.stderr is None:
            from tkinter import messagebox

            messagebox.showerror("NeoOSSC", str(failure))
        else:
            print(str(failure), file=sys.stderr)
        raise SystemExit(2)
