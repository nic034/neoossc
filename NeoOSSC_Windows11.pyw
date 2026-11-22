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
RTL_SOURCE_ID = "3ce3abef56aed5e4feae2d7b95fc8c3d6104736bf565c45905a0abe41288b030"
# The generator appends PAYLOAD_SHA256 and PAYLOAD here.
PAYLOAD_SHA256 = "7e5262a2450b956105da9e6ddb16c906c10375f604542f5dafb1b0ddce1eb3d5"
PAYLOAD = (
    b"P)h>@6aWAK2mk;8Apo(Xm_5<}000~T000vJ003-hV`Xl0Wpgi1PgF@mMJ{xBbS;lNZo@DTM0=lNFJO_Pq*!q4-YFEMUy>_v0e%uL"
    b"l_0lIWT%`D25;_EUYF$t(lC3BB@;Y!-x+hp-Gim<LU+3V_bdusA++`(SEV*?VYi(tNo96=7*(cHM4bAw5;rwZX11%gcJgMNH6nVv"
    b"5cy%${cw5Frti(DaXh^Rg2;}t5Uiy_@bSDijw<-Xzyh3I+&vvY!k&Pe!15!F(mPd-WdkXDb<{nkO683+#^;%5B7l{^m+u@49!qO2"
    b"2@=*%nJ0Bn12$;5!PoJ=JN*JsO9KQH000080000X0DSd#W>+r&085Dg02crN0BmVvWo~n2b1zR*Q$sCBP)sc|E_8Tw#a&x-+s2Z9"
    b"pI?FEi=`@9j+1keJ#i{kv`oj`BTHIIwvXQyB!(i^Ai%{%H22qUf89M7fTWVzmrd=~u_R!or>E~XB+21_e_Ve`{+M0Q?xt7C?Wea_"
    b"^UH+(e|CL8Ge@4rf1hpB7Il^UlqNs^Bl-8fvdND>{P2r0$z{FWH^t++OU^FO`IpK2#@gh*UUj>yvB~?oukx&;x6@=^EiaPa)?K&#"
    b"_0_9YySk{G$5+3bWcFm6eNBrNZL+n^rsz7GCtaN^Y4s$l@+2?Xt|=CMXA^pMLF;Ys$HKNIsaHw2rZ>xCX{**IdA;m6w(8P^o==wR"
    b"ta>b}$E4`6d{uWzR+jb7<`?GFarwX7#%7yEY4Oy<+6vZeWt*%_Zu<r8mR#wMv~HHH=-4SkT-sIVp;^_9X&o|fl)78nCizxWc?-~Y"
    b"b@Q#gaGU5`EnZ7Db=xIJ-rY9YvMZJZ2fv))ueoiD$I9l0u-0YY=<!{)Pxf`+FkpGT0Y2NcTZz$P32{~-NRqdEg1+jStnE_M{ppE|"
    b"s<Txt_w?9jO-4W4@s8$TM?yZX5ah(?&*(VyW0P%OzNCdV0KM($6}qm*ZnA=&!g2wJzzh~Cx;E)sT8TjaLYN1{r%8{V#1rP3GkKH~"
    b"R5*p(@eN?fw%d}ZjdpHpoGYvLdK*9=fm+(E1u{U1K>cFR5N3V1t{KL!b)PJ=idVwlunJ>K&)?D!>Y6Fx%i31Sju5f6**Aa#40w1_"
    b"{0Zl4?8-I`XqzynI8Q<0X4}x2XwMs3{`hH!RFe!)->tI_7irenlaNS6LJ=nl10KMaoauEpk3#;m!X_zJSTfla?fN|RThJMnws^wJ"
    b"eY3=pxlQOEfT%~?G1KykW=HfzKSr<OnTU-2_VhY#n_ycCbXcTHD!VfbXTUe$^viv#>YZOVudyc64B=P#v&O5PU3Nm{EcRNyjmioR"
    b"w~c)w$s?2j!X=#Lw%X&4a0ppbUId(3`%VAE+}Sq`SgPUk$Ws?A7wD#ITs$7crI@8{I^qpNU%MqnDi%dqbhr#f^U+(1v6N!_Vg(8$"
    b"qR)#JNb=Xi^$0Bd4u_5j0W892WX!y$we0t7vn^@e=OAeN<vMUYp>A!lilLvnf-%C}ovf@LcGD9-ZnKvDRsj}9j9nJAU_~h86J;A~"
    b"6t4DwuyW-*UT8$(^!A>aE_F|vi1Y+oo+@dbDUpi@s$CPgFl8&Dklt#OmO<PbCMNn<;mCyX^p2>bthXQy20(?92-@4LW8_5))2)+k"
    b"N7T{TZTqV^dwou1LvpWUT_d^|$QfKNDEsWkbHX`^2%#?sCS`u}SUfqpEA1l*2iCeR>v&bWX?%mU+$)xjN+|x;v1{&6^@8_Rk@vzK"
    b"hvhFHla9C~IoXi>v){KRgu8J!(O6N>Bs?4Fl0B0GLp_i#7qan!$WO#SZ)*IeE!}b0uCf2!7mZbXGyDays#ib@OGMFpqhDpM5n+<2"
    b"a*G01!Sb2RfDNvK)D8>?dMoP`H+e!bm~5B2Z|PXj3<3$r9pa#%KluF^Z};_vkyb2^NMT3|IaiV`=>g_I!czy8N9S((${ZeJ#N2qH"
    b"$eFf?$+D6F>L1tq$R?}$6`2pj1dUNi*VZg$pwkK2(3vowXhXW{YFTf##GHfyB}G~!D<A=kyI-Oty@^Oq9Ffc-%aV3aq`aXumxfj*"
    b"zNvy}Sb!z!<+5*JV8~`<hY2$4ykB-=8j<xxB%Jr8j)8M}3&NzJC165ALbR5^-w9o@<;SYMuYlEUm(h8KqIG9Q-G$2lLKMRe!5}FX"
    b"^YxlUq{s-h#;nq7P3+}Br5)yaGEYQVL!i;`7IdXmS16X%mLS}LDHt03JtqRra*!1<49qQoiWYk+9JBJ4?oBMU>T$cCI81<@XrX0Y"
    b"<+PQEn~`7_ql!7ar~qG@SQzL|Yy+9yngAn!Xd$v0`6wmZJe~x%_%r0*eMkRlAuszf5B9fvKs5|;6G5V)1mwq}gsEW_Y`+?!na!D("
    b"+rHW2;Gj=p!=@E;pNXb!Rl?^rt7jM;%$iSikqb$ZMkCxOIf%58haEs->M@4Is`m$9;s}Pd2wlD<*-AJ61VW=H$mX(L*6c6TQV>f3"
    b"_Z7qu3GUuWBjffXE>xk?x3X<y1-PxNx_Sv%yr-Z<u6l<pu9}#lV|f5lgb*jzjN~{72C`D*$C52$dK9;D+8275-F>`Irq}P1%bV+W"
    b"^N0D(^*tW`;eyoJs;Fc~et+^1>6nR_r+mMTi+=KabkYi!g}hfe5rcbUGdh*mcQ4C=uAt0zD%ZuNrj3Tam0`~&RnbBuXg39rM63yA"
    b"M#h(i+mgG-h>pRAjqmr&SOUV<S09b2Q*Wtgje|Z(W*Kd!kBDcO=XB*QtC(a$DtAIpP4orZPWVbD!Kj%KWP4CUEaM1X@|Cly_@6A`"
    b"o5*Y;Dw!4$*aT6|b7uP!234MIneFhyHfuU}4|vBA%MhJs?HX4k3KJqdSQo)KNEO3`^-9$V8?f->DnlmVQmhh{^mOjNWc|Rv6`=L9"
    b"1SS;lNQq4pCIkDRaDEkAgZ!__g8eHzh>hc?7#Y)KvaD$>dIrCnC@O5B026mreowvZXn9`Us2!z$_DBYIXOG0Lhj`AJOxQ~h{m5D&"
    b"BR>T{)jhF!guNZhKo%fkBh$4*a1tD?1!<CYpdZVEsSUnUQLS(rmPMiv9LuLAKN0STn1RIfcjz|yAG_>3jd_6QjT4fIH{$SD7~;iK"
    b"CKfvG>{ibSLLkjw_M{BG95Dkqa>j?H<@A_IEL6zBQ^LrevZ7>A#dtSc=5{eqiSSz3LL^ozS{W_^Ul#P~leizmGCNzA{w4@VPj*c1"
    b";8XCtS_%FLEE{Zv?R9Ab;#aqZZvhsSdZ6N^5EeeN%}^1#GB#f2UNhE<P<*hZOy(62Dbx<Y$c@8-?Z|#@VRv(QLyTz+Jqi4T8KK!K"
    b"?DJ%01O5eBXclstY~(!&jp<hO3$E&l?e*&#CPzCl>JzbbAe1NWu3layJ646$sI<_gs4S~%*boSCtw@!7rwIOq-&w*He(ykT74Pr;"
    b"4Aapii94oPdfup4NqVLPtF#dxLSHD<L}rVJ%oZ0qa00evVJTSUHF(`1n4MY?NZDm0byV1$UW^YO1_3@_aquhL18Le;3<KI$!b5yW"
    b"A^@_ca}my47Ry1`WQI7lPsQ04jMK#+4k99kSK3(1PAmjtLw{{(4JM4&7vv?d>v;*+)9L(4<d06&RgT4xm<0$5k&L51Zw7Ln<6FX("
    b"F|&$?(LpKQEdI-~1jq7$w_tn7&c-d84FvB!Ox3K(let4$cs)X-@S_Oig8xSDX#qP-j9sjd!=@nU$&}2%n)M^;Jo?!^KrUOI?-9L7"
    b"9V(ZZSc!h4R?It=^nxU2`(<BdKH9bc8cMSM`s@+GkV?Qah~5#Qm3uM9vQ16T1rL{x&5~8ci(4Yx(LK92L{N(+gHW4@c2ubx%n0RC"
    b"uRc__8n0XVDUcGmF?DH`^3Sq!iN5mNxkExl7ejJE?}y~v@>}*OLjGg+Uxb895?6KQ!{Xjqf>a770d2sKo9J=o@x?i5sOAZRv=UoO"
    b"1go0p0bq3!36%%?g7t~i5GE1}KRF~EzAyofEDHau>ZJBSp(LVEM3;mRBJhBSjhT#~m?+tR<!ajWJHe%-O3Z;rVXLuY#uA=iGH2h&"
    b"OSL6Le3g?B5f@faL*^-IJnw=F<t-DCOU6oA9yVtM$Y6gCjVuQg!9Ao3^6%SJ>=JBWl(unhfx49;XfMwZ7X`KzZX+Skh4-+gi`g)R"
    b"Ue=Ao`Er0Kf@UC2is70}REngsG^4;+<WP!l)*%Qe5ep@rmB1O!%3}JQ0mEwXW*n2PU8pG>RS2H(NwRXwj-%mxMO~`P7wiVQ`VaLE"
    b"UTX?<nAcVa-SM1T_C;&P?8-<TJDFWwixIAWAPxwG$mt0eRCcu6s5ciGorG1Q2_Tb0_9KwNl_tDAWJ`heViajTc8|uZ{>YH<ep<3B"
    b"O17%ndI^o53%lxV${#giuV|MLxg9f?WRh}HV~RG(((S8kgTz$1H)T;Ftk(7mj~ZtccyGWl3nMg+f@#<;HBOx(n?g*vffbTx9W%$K"
    b"ubdOh?yiu+3bBO+nPk>#D8R%pL|HV#ZaYA)V~}Hbl@NbSL*DFnq1>kBfLdc68z2%|bD)b4DBjrN-h=IoZ1+4YLslKjJ&Dhd07hgy"
    b"ob1Po<ZafHWV-bZiMWwd@(VTC{K#3n{D=X?MCtzQj5x#|pluEU(YG$Z&+%Ybfpm(eTAUVV%L!c}I+U9zc7ew?wsRp#w?6{LWGldK"
    b"&B$s%(1XL|eN`5l0&5Io*iN<_dVT7glG8%=yW9#rT(Pn=u@A`(tNy&$57EI|u#gLsmD1#qjCe@emgN$wJPwW(UEirK9u^;;j}&%Q"
    b"@5niRv~n`z(nKqA&I`$D!O~;`0)ISZrRe82pmebx`h<MJoc|y*dBdS`AVxg_acT!(MHv)wZIMe9<J$YPahQozUkUpt)4OmvZ-#M)"
    b"=#-{#5n~{t;hdy{MveB-=C#kADUG!?NJiu^LYeFANtlj=HoI^`Tb4YEvTr3Qhb0IumgtHhNhLz&kz{l^u9d{qt00y&a1>Fh%Q=!x"
    b"MqHUzFpdM-u@eEN^o|~fT_CrbLhLiu5Q1T&P9cjfe{)P562$CVA7hDu99^2xqe^OuL;3?u5KHg{E$ligSE=$h|4L#Iggc`#M1Ybq"
    b"BlFoLG#UlGH^MT`!Iv1B<o6_>?T=yeaB!j=my$qE%$9Or>tZV^h~8vcz4Um~V297MFN<c`Z{P>O!XH$MfJR`k;|(Lo2{g(AhE9$s"
    b"XOi5rxk$IfM*N^2<PBmltWIA4z(L*?wgaIYdE^$6T>$vg1>}g!dwi0-hdAYT!m#gwo+)XomzNAO;=ow-O4;$c9$X$&DUrwmdYWwA"
    b"+^c<9OfJMsm$6(|by+_`nUHUpaT+t=C<+P@+b65OByC<Y-Ozy_l{@r#I74KFy?*Uf(3kn`O(Zxv1ovspoZMQDxg|gTkh~)_Y!>wT"
    b">wo;?XYiD1N$|p@;y|n;5l5;T(&tFx01cY!ac5{l#e*;yONF7Vlw9yG10rx(%~{f=u}49~zbHtDjJFx!EOGlK!;lGE7=u^g0}A3r"
    b"ppx0zEDI(W70E}`BNMUDl-Fj=qM`~lF}^I3LBmP7h^AAO#fr>14s6v7L-nzn#eSjK<n(J>LAtUNNg^G_cWmOaZITMROHQ>BDkH9a"
    b"p~%#ed2AkBnmLY5zP-O)M11?%)n{EwKrPlldb^_%E_X21&oA16Nh8X|xG)_`KoGGe<PozJ{pPrsuG%d*{F0RA{BQ_kAzcG0(5^w*"
    b"7V&zmGkZ4J^~QX&c8eQBlsl7DFz0X~V!R<ZG@4-kRC|L6iZf51e9k6U|2<nS>&BVlDuR9qNev;T{22fgf7yaO*QFKNvG*~zHw?xj"
    b"GY`3MQTfF27#KZOyJ+?}8tyMrs(Y{v*BXJYs#^aIWfagFUkVHf;}`+!NPR-vZ?`psUK0X^p?DzFgfIwykBRN0v+dL}{v0RTM^qO_"
    b"`VS0MwKm3qG4FF1YAFt0(%6d&ip5mxM1(coL~vL8w__BmX)dd28otmrR%E|QhAum2<5i-5Q1(kg*ggs}9wka&<wL0AWeSb!Xdy_("
    b"1#C|!u_EuvYBq53f7*+)?fkwkiaX{`2xr8aTKGYpRb25hzc^D_y+V#1>1ibB8UFzekwY{t5GzbhFwR5|x;zgxLe7R|6+yzU@t$xL"
    b"iHkCSc;6jLa)yW{(sQsC#SJIEsN2@Iu96@NIkM3LTw&6=q685EY0Qr!Rqv&R&_*t(B=O8dmpbXeP{-;+9W$+>WN$RpD|^hEyhPmz"
    b"Y;7rG+DizYLyBBbHE>)YSYSu-`$Hcr#-;OCqr%B-uQ~e=p%LP&$h9dzh*~=l7S-Z1uGDBP0WR{~6??fbSCZuCD829-ue0`<R10B>"
    b"<&{{^lKkLRP9|R705=+68Yr*vPI@38nbxudwmWsF)4Pby<|X(PJ_f;#58L8Wz9VsX2^e}?VQ51M{RrkA<}?eJ+bs$Xs?H_MhhZpo"
    b"ePOj%k|tuqX;61GFmzbH4_6?-797=g8B!P45p!dM%nJ00kItuX7~$+9HT_hV{YJDJNt(JLBE;VY=}2b^L@DOVOtQyE5H#|(g@ZJp"
    b"h!5YjQI<NWe1+V&5UQAFtYoDsivSoHPW8e1FSI<_EG&rxphTlzA+N7auQ)PDJyq<o9lJix($oLB6NQ-OGLtgGh$SJ1V(TH~K7*~`"
    b"7Gm1@Io7GyWUQz<eNUHjLYEE$B}W3rUIU6SGC>2jB$<Kyzn@fuQ9^G+j7hZf5`|DK^NvQuMw^XI8lk7k2E|IkCsL`Ge!o#LoecwW"
    b"dq~@`t;Pwx^}b~rSj)V4k+Tq=j-EI|qvt8xdz)=m6)vtMQsQ{1ulO$3N|xk(Bk?o0x-2Lfj3igRk?H}aS&q?$azMh06yycf{{MRB"
    b"OoUnk|Gg3`FilwMi?v63m`n%o3+k`-Hftnw8$BYLGm1YsV{$9ns*w_F!AxXiN?=KX8vZC`P9VL59ELiXPK&GRR!bwslx8xyAXhHI"
    b"8`IClZAHV!m*XiwAyPZ)WbiRPP7iVrM)+T+hty?A*>YDczNw`eK%+*)dTm{4!HFcm-JbBJ;+%%sGa>rr&0?l1lq83;R&@`aqkfp&"
    b"nX9mn3?x%WRjUgUEI6g-NV*Qa%lPWFq9eMnLweK-$tR6k9R)D9;j$8?tQngZMeBk}5-6^h%dBO~Ox#hV)RDnJU_mM@;iF;|7gvr;"
    b"*pGuRI@B|d_ao&b^2EX!h(9laU37x+7wU~MJIfs@`Xw{NaeAiG5=o`Aam~Km$GMo6g251_j&A+g3s;XyG8Y+uY<%f5|57$*3gA^%"
    b"eIwC9p$1V@-cC}-V9+w~SLkl!0Y_+(l3q?cGbHL^xFv_8v^}8R^du<><4NV8uy+9*a)?UE{!Ai6A`e*J0qr50vp?rGSa_(gYvU`>"
    b"Lar$C9qC_j$l)Rt;&pMMeuxgEZuooW4T|WLZN{rgsWl9`LQ;k&u}dht8@L&48R;R{Bw*TSUr&`c0IdsdijhXL(U&m=FEmQjvfA(}"
    b"Bjl}HP_ks3+krRPD%aSPT+?%0aBFSzva4U>f2I7(m;5;l^E!aMs3cw>i9pLmC4##nnebt55KAb94q}1y^1_O=U9rN@Ytn4BtC0v?"
    b"qv0F%wIeZ+t1BTM0&5o{qbT?o0SG?<Ns2h^QD_DR2lnxj<17Z|7$o0G3VOy}_(XO-%%&WO!l(=h!Fc##(4i9sCDPDbJJ|LcaWeQ3"
    b"=jixKC)1%<luu39!j3dNGfTV`7tEm2Cf2L&VbZ19hBR)9HllS+e<!~?cgd?ZXh4@a_9<^x&SkEx4J5@0>zTx&D=tINQ3Z*zK{yHY"
    b"9<1D=QoiFuX5M-zwCrzi*wo~8zvxzd$@Nlg$U4x~)a8@ld6hlYT(-!TNA~EtZQ=?l*WD1*6W3}*C01~I(qu9~)S#}~bo(vainUbH"
    b"5qbGCA|lddnYC@y@{x|h5-xAt``(7p=7}7F86@NOicoMfdeop7#z84pWWOVb&zg<Nc`KO!0-W1Sq{@x~LxqtyBafne1i8DcXblb+"
    b"MC~9Z*acAPc@Jw^P=zS6-$20aD_)vy0sMyc({e@5K(I9d8sng*gw3oLFggsmvv4K+T<UhjL7uau;(xpHpqRy?3c(E>tIpdLw6U}~"
    b"5(BCBfoa8h^3CoAy(0LEu(lJpdDQB}K?JE6vPass4x<~c9&Z33B#_At-j|-x_OwN32jC$pWZE93igv7KG}+h{RS#j%S1d=>@C^ZF"
    b"us91X<D?`SQfnz))K(D@0}?8db4h6qr#2Us-TYxb2$Zuxnad{ABGLJ3kVLBvL}eU`bwXb~K5Qpxy|^l8rQNjR2FBP8wLy`!FP&TD"
    b"oB1TBsKd-{6>*|gjI845XlVLj8(?soC~MKm>PW|V(@yKFwzlhwZtv|<BOWxDs+=7SZw?`BSvk^AWC{O|793l1RE5d8hw*KPR1PIB"
    b"Z0z?M@%58aJcbthUK2=hMB7JtIHqIBIjB^z;jXJ%62OriNN;!C3?@k-7<>Dew?;InP1j<14=~P!d%oN(4yGEWJ6%w8$KB1xb6>U;"
    b"!yoxkr;dJDp_iG_5{}E_<(x|o+mXxBUG|6xy5Ay%EVU7u`(d69Y~%6JL`TtE@^qCdDVYQGcxo>GY*8o*?*L`S`2=e2=a$1FyS1$j"
    b"l28y-wp{r_3YX5zA<L{3L$S7EaUW90B7NLO1j|!Vm)wZQhwDoz+2bD0dWq`Bl`7*<RhKQBx^3fyv_#_>UJ$8p@}8YF%mKML?|GDY"
    b"q%(<M_AwE$Wr+{mm=D4n4;;|^NHVG!K3y<u#)Wh0yYlYNb0i_{dIiyjz5~F7DAHz36McoW2q)eVpw!|A^|TmUzg#5Kke7L|E}%Mz"
    b"ej5@TXa{R-TzUf<*LvxL@TO}!1I=nZj&xK=6Cl?cR#uvR8tc?vNV#2@<3PyHnP#9g*W}73Bq!$59c)IDG?1DRX>tqg#$+~2GfiBq"
    b"9tW}pwHUq^ToO(a>pSRqLRA}Uy6h<IMk3#?N<FTj^?6%u_iQ@Hfo#f$e3Eej9qvuEwxp|$V8Kl)d4x$K?F;6hJOssaqJZ47kDuUV"
    b"L5u{ej+MsX7@5uukX95DpPO3CWsYy-^4VFZElLn`9PmL>U(jYaEpc{&N)&l6Y8L8tHD6Tk6byO~PMprH5dUN64mhgxzBmub1`e^9"
    b"6W~Kms8CEbcdT&{_Lzn_sbSq6rw`qz2afk1t@{YOY28+bYvfK8SNi4#^0<ENao$0O%D5sp)UgnxM*#G<$Xx<zI0t1EV1h?!dAfjb"
    b"i(C8rSwS%@Q{q2`<i|TLNMdi&m0uvgg`5|+$rR3r@G&V@&g=p;<06MPdHr`5rmue<!|(<+rb|NH`F2xwTbd`YzCsI66n>VJn=gBj"
    b")Tp4#Ph{ZTojVZf4;vR-Jjk~4BARh^Iaxuyq~~CHWa4ZWU4VXh4)*soZ$v5H_ZsM6y2;0)^3H9bSp`3I+@6?G;f5plvxK1)8mo&i"
    b"wBxqDHi{nlFpL0_`SDBPDET>Ej$SsN>~$KFs7hSCi(vqmD%;3EB)!kGF5;W;KDq-qY-G<-Mpz0mk!%66jjHMza%ONmsbf_4gVP8b"
    b"r8PVuP^95;aW2&oWc;*Y-&IU$NO*6mL0MfmNi@L3U71E^9rE|X8V^Y4c5vL}%yrq0u2Cy*&V>tQ))q$}crL(3)i#3@S?wcZbmeee"
    b"?c?WEb4tn3(RF>ZF&RiTSFmfi7(X0EfbR|vDK{!&8&{jK&PI5G>^sP{iH7ElF9l`u24`1JMEt<zh<xR32(UZlIxGOpxpqmN9;e+4"
    b"DYX}`CsP4&tSl)~(8;Nqw@jQxXK-f8k%I(*t$J22z;f3aY?Fg&bRItA7fhlB*|LyA0C<0)Mp;^01~t*K=@;q$V~QmZ<?!TDQa<jd"
    b"jb`T!GxK=k7}W6FxQ4y$iSeGaVCNM4ag2h&6*Kn$=x2NbKCh9nP_Pbs5uPt#i<_BJE*T*d@C|5C;ec?5GbDr|^mTR}m7I`STrx$O"
    b"gJj3RQ1&+d^q?Rs;-7lVQK>Viv}9cq!=dFiDtK}>SLrjtje9L?BPZaEkr)6-G|p@2aW#%WN`vA3w+nVqib~=Uaoq>^qxp`JFbisQ"
    b"bK20&FhCi$WK4TXIxGX^p;|Cq>4vsl)HfndzTeIG$y4A+OmPucjqBxxT~?hQzz(Kpxz>P)<KyZD7A0H`?gucATcNB(SP<CC=x^Kg"
    b"Ky1C1(8q_UD2$DF)IZ9|Lw3K9nuwiR!j17WBPH(|g{sE}V8SsXjxUG<d~UoEDhXwc40Aw@oR#vZ9XaT#s&ccEfj<F>!^WP_3k<5w"
    b"WQ;%>YO8c{ql>S|^Jex21FbY?DbEIU@XVl%jcpi?D`SSCGz|azLz1&qv+DFFxF5rl=tuHxYsUJZ3F$8((L_j$&UA1j_XeM&ux)e}"
    b"^XF$t<;DxK6IMlo%9dhd!#qE)+*H=k(kCg#_0x)ddLH~ZGX^&_9V~lIFosn<et(MbYqa8nz}b4oS%8w@UXTy?>j94q135md7q}7_"
    b"^Gt@|uTJEEHN}3JM};fj@Eh<!ahgMJzHoZQKg?@!M9%M>Yw1N7Uv)$QY1H<X{5RQ8?3dPlLP%wI!vU?XD#3UyJE&fUH3OXe<AS4q"
    b"TW(!~r=iBErVl?zN86}f!qra3$q|`dHY5fvl+2}E#Q{nJle_!|6-lA{aat`&Ze~)-?Wd(2mK<_4pG{`XLS!z*MKHNegFi`tn+Pn0"
    b"2g93K$b0H=VS~(LDQe(`dBNGz!RVp502z{6IC5Bid`yE#&H1Pe(`qNSc#bk~C*plK(Nengj$FcUk{p6@e#VZp9tx5V8cb6y2w=NH"
    b"6;{B(0pH8GAuacXr95?-PajcZ`dz&vipKb2A~aX{!Y}b~Dld6X^jZzGDg*86<Ww6OxQG6wcP3J8#7(`mAQ5N16&duxd$zr#BG~>K"
    b"Aa=+LI-Rs+vnaGZNnd8cSX;!o5SA?7hKy&7O{-*rC?1@rkpG#8#UE#ce9lSskycF^comQ25)*7N)(?6gqdKMPmRv^n3|FX$;c>Xe"
    b"#x{>aIq|$NmT#xn)#waj)G@oNttvS@otC*vlBkm*mnJ?dgm84lvG|Zm6BOtA2T->I77g;;^&3d8MUw6N7d(+M=PpVK!*G(5ya*D~"
    b"xi|=ztH+VJU~c*0ncm_e^SSH+mv$+R`zlT*>f$4Kay<bP%o#KOI~VnLqrt@5^5<2(U9C`ZbznBDzYWQA#D!{I=1toSeeQGAk`I;7"
    b"eeb6X>A`3SbqY<qf8bb5*KO*3R%)iKj!NjHdn>>)hU3(1rG0#2Oq&3Qqs&a`)eMS-IkEIo+92irxgwQ+=A;i=N_&J#kUo2KPP~Z>"
    b"b$vJp>^x*aQqf8zR-|es4V8^Njy)@N{_%#Zn>6Yb4~4@%q3}t&N?yOdNN(L&OE+?^lBi?dOkCm3$Ycah`G_v}1RQbWM@l*xOgESo"
    b"a~mdbavPf{9;5u$w_!G6XoPSj3JNB1V+^$)zvp{M22X}zI5FBaO9lBh__ZO$WAkVlN0d*E7EVLaQYrIIv!xn2bURR_V(Po!rcP5}"
    b"cpj$(qZ?;~n~b>%=B{rEH-{zDt1)qKxKMheH7zzqN@@_5QG?KBrsb$7LE^*{4*(k(N{;uBwe%j@TR7Upfmc3I80M1dMb_mc415cP"
    b"6)wE0b4H<eyqsnp6QoJVuH{F3!RsJYz^R6j_MAz3XMj2~!ZMC)`0)dndf1dXrfPYq^HOH!3|#I=^bd*f1P#KtFf!7D>#}f{%IH$<"
    b"&Ri}m9>%`NRElRz64_l3eu^+8kmb5RQRyv0gonjCb;Z%A$?%XOB&xj&j~IH?YII7{??or^H|;M&aX_u^ODe8Zt#*%P@0Js%XMXHl"
    b"<yJnhg>_1?dq?(rvQ;LHocytdUgQ4qL_B-)T*lf?_?{<zko)ikxwt{B3qK%JXRb@F`iavXoXe3$+|17F9;<R1nXee5LQr#8U@10u"
    b"bpWb#shuoNjSU7jBw|=b%qallXQlI)VAM^zzUcf<Tapr2+nyO$(-3VkYI*QVnyU=(B$tyEA;e%hpHM|`G%9^{4PqzGN@qaK5z~=%"
    b"^H8XYWZ<JX9u~7g#Yf?S6h+a(RwR&oY;{BseuR4zh4GWi&VKScq_IRYe?cN0mJ#^**lzT+DPy<EdqklX022@YIVKi2xX?#tG?U_o"
    b"^CU9e6^g-y07j&h=oFNwWZ4{qx5egZ#Qt(I7XeHf2aokun&F$GeZ0dOmwFUv=Oi^FCEPk_T9cwi7f5{1oyJ{Y$qG4?g?+N22t&Cp"
    b"MH;Z}GbzXtvzd-r*}<4pDA#gWR7ZMDFIr?<Gz}njklA-b1!?bmEqX#d;q<_D=Js{YA0CrKY!<}T!M0WB_1FL%Z=m_nLay4^!{!u*"
    b"@d*u_)lK`0J*5M0x;jE7{NW7&zi3AxY$0V0`CvF#=w2CaA%-6Z!Z}mzM;oZYIvpd1wwhr6NK>#%shd4_#vU7yCwV#<_D83Ss)wX9"
    b"JoOV_+Ohj0wsjkZdWCrlVi^QSXH=f#t(Q=OG%QCw?S)(novyKR5L9U-hmF_Z2179g^7Ki-sGw4Ffktyp3s{g^L>k&1IZoz2z##yJ"
    b"k`q>g+ibt#I;T1$6m*BdR0<tU<KnA2BycZ<`6^aMGy3BF#%qghmb#JVUQ~y`t4I<Tr#s*d7kEv%Eh#3SvB2l)q=!;r*oij~X}*Y7"
    b"i+9eXey-rrzPS%C$*6z)`dpL;k`M$3w>V0PXO$n@+Ow$teuS7Fu1&jjGLf^hM;KTWDS*v#j3Aep4oaXwtQp@}I>gB?^WJkBqV7Nb"
    b"Tk<h$=(h09G*@4=F5GC@DD3AuHF%g@)B7Bsy3<jq4m-#wfJEhipT_2F2XY;Jm}W3nTnkf3ws{j7rOR>Uqz}8tnND|59c=ab#|sR%"
    b"y7!+kqWiwVitP*jGFM)2oc%VM_a`BWT<4S}XU;$5adtgVhLLneWIqOA&l9a;L*YYSEPYwN+u~TtZSUsW5h9^(v9FH}oqqQsn4j|5"
    b"1}A8SD!#3Cyn$;iYl}@^cA5K5j8y6!Oy(Md1l))e*C~cb1s^@Urt0M&E+2<~6hM5#jEA3$Lq$#|0<|2#3psJuT_@kJf~`v)Jw~WF"
    b"KaNcx--78ao``4ZEfO%BNadSRDW-O*=;!Jr7U<E&pZU?1{D&?ESn@77CmL1_m{_VaU5(nXc`Tl0^!ld@RCEU`6W^tn!h@`z`#i<}"
    b"sSwZ`l;aU8)i;$$7?E+1pK#h}@Z|}uPd)lsjc376w4F?BG!y1>gjuig@P*L_9JDv)cnLD6;^QLy!2}8})bTBJ2SV1kx>{FjeQ56g"
    b"h0~?RC*FSIdZ49kq--x5=I^~O?_x<2K?JShMeE0<yGrQgZx_j(r5h%=Kil}*OQY}z&~)lsgi_h61IQX(O+T=O3}aj{=8k>pi-pW*"
    b"Nap}>`d=P!NH`v>gY%(6+l}kPgrsfJ6uz5Rs}_CKi=7)lDMf^MAxB3^$=}eC&zbNR{-Z`>69e5*p2?9X;YKE-vhe_F>gnjX7xzTf"
    b"W3ZsF{4&0{Tx&p`HRwx-<%MBK*9cc;gsX{$b<qS7qMrV{jywZDa4CZ!mDC)&i()({KDna~w=1Y}5E>7md=6p^fun>FC>_v^33PK<"
    b"80T$v!4s_AAx534cbbGk`Pgz@yDWuUgyT;hK64Ddh_0P#k0Cs`K%$uMd-=j5{RM6Y%LMskm3gwm@0mSA`dC5>_gy_dmVVJ{FlAWw"
    b"HB71oG{q$!QH<WHJ3$Gr?%r@df2>BX_(Gkz<qrX@K5EP)u9mEuP@QYyy8oztsHz8VM25o1Tte5f7C_fWDqPqy5Gn562|kt<;0j@r"
    b"^)etz5q5vS@TK8GN?)`%TtwW5+1)Ie-zV2M$(QNf-Sqn5Yx4f)4u42)?{5CMn|@4_ha3KR_OFN8^+R$yyZbnQc$mFQ-hMUH+uN)8"
    b"<@D{<EV-I~!IzW%bve6zNWOfST_-nK{>%J+mfSx~@xuH%`EoaZm|y?F3trybe!ZLj@!`RIxVd^ayW=lZy`tUu#pHH+_b{K`1CG!0"
    b"ce5C#WHP-cuqVlv`NM~sPY)h=bMu}S`I`K5e*G>@W^-O>_OIK!+5J5MKx@xG62vq5<NW&a>eD-dB~9Ma3fDIe$<>@rMvpz*qz1d`"
    b"vu<?&L+gK>-Ccg5AE$5US98J_KCAV9{%}oOFz%)T`Q@jp>7BX#ba#7mKf6c-g|rAE{BC~#&xB5(i2aXGQ@;>lm)7_=y}q1bujtH%"
    b"t_jCYzTSL-ilB2}y&E6}h?*tuX76X05A)Bn6i?DN_n$t_6yNs`w5XY0T_xAEOM-WL_cghn-F=>4G9K<`x6}C@uylEIcZXGOu7!+#"
    b"zL4T_pYXVHRm&nVu0cVw&!CS_*H^&A-RwU;(OE$y$&gC0{`8N#86!HP3G-!6fZ_H$VI)ErDZfI02!!#KNbDy0c=K-l9@nCTb9r<9"
    b"dG__*#8@Fb2a=t>y#Zq05+HMihado!aBuIXAE$rJ?jy>;o<={iohJ9Uv&%XDL4PNDBm%e+R9)ZGS#h=W3tc3c(j8+35U1Ru`9zEW"
    b"0=#yFLwn<QF|cQ0??a+Yu5Ru@f#%)xVVW?+^uKRsc=~R3O^9M1n_gaix+8wW6L^E5x&K5QIKP(Lz<HU)=XdXnV=|`O_tW{+r@JxX"
    b"Vdon{A(mtUjBY}nxIa$~E<c&Sr>!nO=(QySR{olNpsRR0qsON2KF^sQbsqw9t~jC7@d}DZp}t=(<l7?nB!;KJ`-3KxSb60Gq31hd"
    b"@L)M0<WPR^hkQt-ZTO;}7(Qi<VF%K@B9n!+zFDPk$L&&5B5Yt1+MNVIdyH@q|6dGLT`AkC&yI0S%d(bEP&BrD=Wism1~IKgTbJmc"
    b"=fTNhe!xaAo{BPp{YcCtvcW<j>7X|#G!_gI5!#(41A0(?mheZ5N!yRdx*qwD=#uaG#1{y|e;?$#PE$salyg0}((<oRdDmpDDgbSi"
    b"LDKK~urII+UnO?s4Eo7w&5-Ch9=Xr4CCy!H{-tk6y``yUM%qqh7@=@)%@K892C8|nqBFx!XNx(+pW8%eRK6!M{1C7EvZ~K7Ip5fQ"
    b"B#mptQWRBZ8Vn5Pt81O|mcOeBoO2wy%~m)XAog!>+{0v1Nw)<T5k+P8^1YUJ@I_3+_LoL8qp60&p~SorFQK0YW!u|Le`EJ&;%%A<"
    b"oMjD*B-@&uI*Bj1={c+3&vxZc*}^te;`$Bf<oDf-x9I#YT5c!Or58<MSID4bemIc^$S;1^sYK4oI=ehie#3OS-)RS4qIT_jzstT4"
    b"`n^_HwlTQwU;X#S2bWxQ&L7m2gY*p@&nP}?C1>rxztD!C(>8qS+?a#VLa3vV_M@|5yXpC%XLE5J0pXnf+f{3%7hIDLd*fo+({;*J"
    b"TKJ>RT!RL2Cfgg|SBnW6yp{`o24N*_S7XbIkbBDTN`m2aZ^aYD3eWlBE`=d(vYQ%(d_+vwzOs2(S$BG2ohuj3A`7?_caVr3l@B)g"
    b"ZQXU-Uthi2?RFQBRew=8kFQ+0$E)87peaiC&~y`zHo*`Pk)0g>mQRoK%zMQ7n!3W&D10j<+oE!X&K4`mZS03?m30{hTT&<G+{acj"
    b";G^k`@+g1Cl@G<;z!(hM@!Uokb{Y@t#o!ukS^Z7-{rxX<;sG7XXlBOg^zHr4)u)Hq)z{dQdBb<A*O_#CBGCWjFTU?yT!iJu{2WvV"
    b"%W_*{9|=qj*qc`nZuU*lK9cYz-fsCK28580$kKYhMYxgEg^B+Pp@WZM@NX;qxv$m7ozBC7uqWc3NpiDdL&PVxgUobWn+;z9CRsSY"
    b"_Kj-yKR(UF^ke;u0|V4^tRb0@!9;YisJ~Bq-K2udwWcVw<XtWCb-hPLgT|}FR}kD6{cLm2HC^y;NpQ&L);Q~h2}m*l%#lm5@g^aS"
    b"@5j1h!ixXq$9tbsA2N=7**W^Gq*!S9g?iPVx$)&~Vp8*`Oe&GXXC#de`ADT(JS>caM0`IoIcyugOYQ#9M!gb|T+UD+*3`&jTK%lo"
    b"UYqS?>@W9qf=3w{BA&UjNFYHVTl%=ej+!d!Gz_WV%+bYNJWKd!=V}plT3&!pce}b3Amj>VV9lxM9;$?FmLJL1V5AOr+@N}x+p$nW"
    b"bMz{<>w-+_db{4g+O7953C%Cd$8CAB?lvXe&i?{XO9KQH000080000X00XNL<!liE0Bt$|03HAU0CZ(@baO9nb8}-cGBPh?Z*6d4"
    b"a%Ep)Z((v|E^v9(J8O^Q#*yFWS9Ewlj&wL$Y5a(9ygI<%bsS&f-NnvkfrFqB6xot^%U9TxX2y&8@2N+3v-yx_#>nAtGCWJMyQ{0J"
    b">)j>K^Ila&9XC?MrFeUD^GYmc--;xz+XKA2&Dy<a_fn`f-sDo$RnulwDXJ~KUCgeoL{eR<tT^N`j?6sIyST^-oG9XE2auJ#*fv!m"
    b"Hkp!1EA$wDi*mVb&GbYa&Eq~+`#js2um7W}(mWS&yJvtkJi#Ob@tqw2WZO)&S)$BXA=4}_FD`C={w2Ek`KLGE|Mf;J#b>WQ*3n*h"
    b"p`fQDJpsybp37Vh*sp`pRC*5=KfL|^{p%jYX17sMqVCJYKuzN|PV!IYYk#{7G5mOKkphIgN_Yu=(`)eY*gX;kAAWg#6TN!-=EM89"
    b"e?<i5o5f<z|II@&-^}%w#e%-|#uj$$;o{;Vm0OX@q)KHJCvA3=(QVbFKK===3D0aR%BmG}@p38fwRkBO^Q*5!)$rG>6fQc~mbfN{"
    b"(-t4&{2+g9nyT@=pUY#MXDQ9Mi$MZ;XK~C@S;4DTHZac%2vXa`rOHssl+XzLUR-_swZTol`Fe5H?d-1k`_j(7tD0z&wFt-WP3eDq"
    b"2?Pd#vr8jEEy`|rx9io{-w2rlm3Hj!@a`+k*G9%^)X1%DWSPh)&r0c|_-e*BQXTRZkMDuLliK0<tg2<{m+}@@EIl}SSYM@Cxm$XN"
    b"c6<4)7l>Gaz{3WG!*AG5HUJM)YW6xy+V}Lr=Xrshmu>ab**24TTE>M`;&)52^6pT|?(q)@H2#y$>F<L6UU}>5p5%@X_;01Wt3ktM"
    b"DlFZ6+DVlkic)zU8e0&crn*HDV08Mx??Q1O3cw>2U*vHq>C`|rd|0zWoYw(?z{d`TLsHNK2Sob_GT^z$`RkDyjtP2wsPim|Tj|hK"
    b"XLmC9`ruiGQovCi3jdTsp=kNviZ4XQxM!i&0$Cmk*}z6V5gUxK2TtH2>5ZO%`__BkKLT0`LL|~m#k)oVOSQ<caTD)<`a#64_<Z*e"
    b"e!hPgP{=%6ArIF;W($llxVlQh)3gF4>|`RednEmqi6I#KCcTBh5X^KNqq)>-K{%OFRt2xwOpAP)?W95#(yjxJKbH}|)p8G#tM)M{"
    b"su#@m@=lKh#(Zc9z*&RFip;e3g^^ynK4;cGfK&YN@!cQi^DE+^@uSIJCZ9kaV3RG-tpxcgv=U}7W8<nE&K?hHhz6W`WJjZ1ZM?O?"
    b"yuGibZ^uBc71?P}5j4%#WOuM%k|jJ#h$bT0$7Klu(XA~Gz@!a@3uvErU}uP!Im|(*K*$B_fi`=jB+4~+_~Exe<!Wu;J>Bd<#Ic)}"
    b"0~WxinLndXXG~y&e|Gq1GqicrjQi18y}Pgpcj1P#n<A*V06j^qcpzy5#d^dJ(uSb>M&*nN{3P$S1%xMD?Dx<f7!XagSqx;tVjwsN"
    b"j`N`eC^d0;?_0?^B7s_JXd`}sc<wgA7|Uta7@yCa0FwX)FDucal9ZNktl&5;gV1DDr7T--OaLP~i))aR)JG&7-$&MmXRs*V#$_8~"
    b"XmN;h;GQd$)(iz<@4c}));b_B5Dwystior@HwGP?Q>b5LtiTeaz}TKgbfiJCZtY_TfV9NOj#&rG2#F9$byyDKjq+o0DK;zwaVR!;"
    b"G{0uGUx(r!0l&sa^V(%duy&31XK!HcuC-l6<4LF}c!e}G76AsMJ*#xx*@}L2>lN``M61Y_@!S=>^tF*;JdMTCsD7dMSr389xEw=6"
    b"musQDAUuBya7}4c9a;sEXlHj}58MKguB!|s;6EMHNNmQ}<i;8F!@vQm`(jh&|DSxI#`xK8&_?#pc7lLNw>>E&#Ll&BDJu8Yh~DDd"
    b"_OG)BGfl#PGKovZgN`7BToR=H9|xGE#Nv)Eg>W{|T4oISax!}F3<u4&#>I```^Wa1+}Xb}l7DUp@3^x2FrA0#B22H?#Bi2okNDZa"
    b"{J%VoXZ}AgjxUT!COW2Kd4_sA($#*!iVCv^mdwBtE1&#>8Pu<Si;qC`h7JP6x@>`t+#E*dPR(iH$waJc2nX5C%G7^1zc9yESDg5U"
    b"f{(}Yb(XcV=pj$8up@3|mO8=QaQ8oOMie7cHX~0(JBHd-gLH$aFF!N~=|nGM<N+kcDHBOn9CRsCZ(uVHCPtrU;`RjBsWIT-LOW3H"
    b"eh03{kk>}6Sl1&)hVCQ_al{<sc=8I2mpsB`j=_O~Y*)rP5|ou`b*oQRwQ)n_RW(*uXsDN9(1c-fp+~CvWY$5;#7hEvPWWHhk|XZS"
    b"lAcs$8)ukkBw!2_W~_CVR0@t2G-LxYku^O`AsS#N4}yU;9VCCnqttY>fzD&{l$VQV7F_-}O?8_UAR|=ZV_fkm2g>qCjrG?1jOagH"
    b"cg9FV3mH_%aGq?ZaW&9l(*%Rty01T)yGucnG}i0h6x!GYr70R&bK3GHpA1FWxQ<0i`14RKC^6AH>i2x?PpW}v27T7d#{-VaLjf$y"
    b"bYcR~4<%@uL>nyA-7r7XGJ|*yao1A5G(_~J-Fy%x$|z&KVp7(lX#kIBq90&@OMbJuT&!2~iA40-G^f@LYKG!IKt)kcq+7<%5mNSO"
    b"e&-^!IDr(+Fo~Lvn}oc)Z#<bJ+GN#-TuJ5A(op-ih!#P3oRwK|D74YafiAQPwv2F_rS0A+E9k{Bp4%J9Cate?Fd;d@y{=sy)ndEs"
    b"?cb--1wIlAjhZ1H$2-Q#9CqlIYtxAc_IF@%To{n&*>$5}WlU-<o2*KSAsbve_HB%2Xz*PvuGfLBEKyN_K?ESxn)x;dChVMnGxmM!"
    b"{Rz#r`0Rpwu=vGhNW*;4Lhzj^B`D)(y@4r3nk1iBhni2e*q$7k255=)5znw2GJ@c=C~{irdm%eaqyHve-Te2PSE7jTtpif~s%gQv"
    b"L)rkA;#YD+gdehk;;|xA=$|wMn4bNLYjdqM0OKed4%jvjPkchr5Pws$!<Irkd*`8M!}H@u4%GNDvmC&)!ZLs!xHKdNWRf(wFT`Sg"
    b">SX`poAb9d>ag8rNd`*lAnZ_S@PORv{ZBvKFbn&KHRLrP7T%OaH6*Ok=zCq|kfpVmG{@y^gEbFSf>Rp2GFNQto(gv$y9vw*dniwX"
    b"e0&V@(LyGg97|*XyQ1J2oHCVnFxj~l^*g#l(KjD}0mN2%(MvkZZt|cWS4zl0$!~!UIn!3W`VvxUe)@x0tV1jzF7vq9q_NnmYZ5AL"
    b"cJ{-o2&Qmgob+}<PtIr}irJTs)SMZn$;=8CH=U}t`$oco8!Q`OsJCh2<deimXLB$9d^0U<yt9_I>d@AQHYy~B@Zev_=ePnF+MLjc"
    b"UMThv85c~Rv|D25Z3QWu6t56eiZMEd;&=|maS{f<{gOe{kPK!h9(3{Rae+kVigf8{ucbYj4}?a5I{kBEYm5yD>cg0b(U>6x0UjCd"
    b"DUzJEBf>^wn!G54Ozm-asl+vl4jp}v81!4Q;selj9|P8FBMbW=w4=C1e~`C#vN1k|DL_X9=r{rBI1Px>cLWw~8wmJeeuM7Nw;;hf"
    b"TRcZtD7KIh7R=yCcth86jwIOyp~ZfZDI_9DPd8~qk|RbFU?*8b65@cJ;*=vr6JQ@<7;n%qjp>+x1A;Z)+DMz8|Ik$(S*bcJMV%a>"
    b"h{mexG<poww?ATp6+gNaWD=g+D#Bv^<yE(`YYLfO-1Ur%*J?GH9qJTsl?gpZ7?u<95@8=qbf;)+I$Rw%hPgZdr{7^Up4E*71H(<o"
    b"_N(T8*I)#pYZW(Xq=N-hCpNFSSgn>A0GoG!Eq(90SbV3tT^*W4a#7hc1zQipI;RAkY@$XUGiA%q-eUHx*W*raK~bd!WPDtBrXJEw"
    b"h!b#XTrrEX)LYN6s#N>I5M+N<R>HIcdc|(V*@7b0;iszJcy~+n!)*p0#CCms|8Ze!)~0H2-757_EvXf2hBYPSJEsDQ=p_|=pW(O{"
    b"%&27E%DdJdHLTdsfML#dvh_U*dpU#g0z)}Z0RG1c<F3J5;4I#4WDv_lEcrOYj1G?AF)nFR@D#c5gcm@N9LGW(l0+)CJ><ln=1_`l"
    b")~I&st^x)MWL}ii2YXS1I2f$#gs0x3kOVVM2jyG~nl2Lq5JH4%2Zpl4s;3WbhKXFViZPvf>U`flAl8$pi4`1_K|kn={p6e;{nIlZ"
    b"yNIAp3M<CS$Z^Mwq{@+~xZy;S!E-EWYT;Pmb1cXI$xYgGuh5=-aaPv_;JgL(Y#kE^kvSUo?wS^+ney8KzBicSw)Yb&kyVj1#VG)4"
    b"5y5WES*Es-o`Y)vz*c$tBMuOnftbF8B!)_E9SZR3EK}@NtFDY;7V54y%_+PqHWid|7jsJ?!ZFq2&RzHVY}`_h>iTQ&j)4l@j+f`A"
    b"i+;^}Fx;<Qx-#DH)fjb*4m(mOdO*+H{Tl%0(rDO{SGz1>t}i;nuJ1iXr>0r^%{PlL!RPHVQdBgixwoFWjCG8;fdfo2cE)+z(}Xdc"
    b"bL6}m+|XjN1;i@>jh5}LlqFe$pFbed!XPaOX%>`yFQv35fi4<4w6vkKPA%dYT#>gHj2fYxA*~O(L3(*+qN_K0y4Dr`wwkZ0vzAuS"
    b"7xTPW>zfpuwK&VGSDm}p1Xf4c<Z-Qt4aQ&myV5<j3c@Z^@=btQ8ODe}hI?()_w#H&6LkcxIQ`W2I*CBB-|B<u1#Z30>Ch1k6M#&x"
    b"I4hzq<r^gP7Wb1uYxhaBq@AG+r7Kzgxn1B8+0IYL#@)wc6U#rv5Ue|VIZXu(Pgf-P#*yon6~sKsku`pyCCp*d$&lZfvl?a0>u1LO"
    b"y!*<->yc=3$~llzIYJMjW>GzW2%^|o1nZMLDh|mK`!$d^GL4P|%|l~rq^wh*9wSb!rOSVflbwXWGB_Y2zZX~Yul{I3_Kx@wpm-<d"
    b"gpVhu>Yhq&sa0K@iFPERiC<;P7oD91jBf62;b=L)6kS%AZ@PV`@tuDqzHl9FNQFVWX#k_>(O-x~G@sA${{T+|K+b?3h0&Mq;jsl="
    b"ubOv}mdx9jjIc)QvZKYhS|z&KtKzRL2y@Ekc@^E58Y6|Z5d#7*%W((1jK_aZtF7lYd37yp!b9Y<veyHK#1pun*H^1sfAHR3-@!}<"
    b";xs^Pm}&}hMbojmq$m9zByEFx@H<ONaI}x7rqMn=I`$vqVmq`?A%eZgr}2Q{X&j!?B+*NXug~Pm!+yO4!g*N0fe*TTvM4%2{Ej<l"
    b"{`}(Oi`PGL>>TR^s`(E5FVHU&)PXpEQBzG>(0woq)2Q!|v<2%?ER^UqIKZZm1f?U-`J#IyIqUwdJFTB_VCo0MP7oc8(!smEAWHiw"
    b"Y<uilGT|F`e8Ble5w;XW5nfMt5nu%<L^=VcpJQQ<g86CI?E7X%6@_;+0#dD#CaaP1WfY}V5=DWtau%m)6ze5!tOVze5%TgKb(rjB"
    b"UN0#W$*Dk(iF5B~VsPl#qE|Kd-Wl*tz%T{>-Tq$D-HpkUUfp~=2d;?AYzw0HBv?lF#DCqqeRB@#<t3qciRX05=QIKTEwQxg*20ul"
    b"w>uB}B%id|vA*OV=A7Qiv=;L=xM7XHLH85)_JR$lJB+uae{fUfn;%}?Uk_|Cwz=rq98R3M1v+}s3-+9%5e=G?aLPnO@$Y>ch@Cq0"
    b"Hqr`VS~n9}x59sWLqT!q1jwQIi@euQAAoiANF@MR<or5;IYB+VnD6^A8koBnblOBwdMIjaAxDOUbQ@Q;%c~&hxdHuanF)1XJI2|}"
    b"8Y;HFON^BwkL}xeuE|-G$@6(fC;OtFb$q!RwUrIJZv;a?Tn6jm)#^+?^x9N!DG|B3hs>+^@h)rqIl3B+H~E*V;NqW9O9KQH00008"
    b"0000X0IXWHuyg_d04xLm04D$d0CZ(@baO9nb8}-cGBPh{WNcq`bZKl~Xk=|^FHA{8MNU&iElo*OT~bSr+At8l`&W!O?Ml)1acgfT"
    b"F^ko_<d~%#Lt==l5F^_Z?Z59#V0YU}NRemed(BWt4Y}>i6bxgjJHL8+93nh)kMQ;Lmv7LtCu2O+7jGG>jX&8Ctee0F7>qajS2+51"
    b"il$HC;Ee%yfNp60(IgNZw9_k`jSmQL``FsaPDf~=Lmh^baX^~j4)NN0gTp<vA-K-A$OpaaE+;d^Hj>`KjwZlE91JX)J7V!Ti}a=)"
    b"nVo=oZ!NgmIJip$Z$k98BaQ^@)Qy*(JiN6>d$M;0g3sXtL()sY1mrV;lk4q)zGjYfzU)UEh6H*`)cZ@sVxZ!@#e{Nvavp*iM}`a*"
    b"ea~4x+|4s&{Y(pu_Z0=ITnBghH;E1GaPbpLni<nOT-mJn%XE<{G=6a7=&ls4b5n0AQTWc7##Xy`zs;QGcH7BCw0g5Z2RMIR_1+3Y"
    b"JC3k7_l2P@uDAUwjwksL@$j}C;q3gZ_kYYM)L#o|s+HbyB|tV%tLjB&B7+5Q@V!W2EA_hCXut`@OTB|?1-#tB4_Rgjh@Z6*O#_u;"
    b"vZ!+@uqMki-(<3Uh9%<43je^ekQzyK1tfT<lA<B9La20&Prj77)VqYOq%MhbRVm<5bERdv$+?1hqw1;=D4!v1Da(~Y6;X&%KcOnt"
    b"K)m1snl;aJl45*=?iKliw5oSXKCd;bt2`4}Tnco?m$|q}VW>3cvPdA~1%DPZszMgUXzb<=wrfEp(&P9`wX8~tkyfQv_)IXR((ll%"
    b"Y(xTF$%YoPQdN;KS|=i^nFMjAxUtZx;h&4(2)#FrcqfER@Eo}s0#n4d;V1S7P)h>@6aWAK2mk;8App<<G*cx7001l#001ih004Al"
    b"b98erZ*y~FF)}hQXk=_(b#!TLUua})X)knbWOH9*Xkl({Wo#~UcD-2JZsRr(eb-k^QD9>uj!jx}oZ4~P?q<8qLxKV+`VypuEYS{8"
    b"S#osAHrQ>xy+cy6L{f6HeW;AYq<Cg{<|59>qY+$fcM;pNIQMg&#E`7v*URfGxZSY;p6Jl?;g$t*X)^R?@G%aOkjI-r<MtRobOwL$"
    b"kR|Y`@Y4|9`*Em4+@U*zOF#GFDvNNn0nCQZXaw({;nv?WmcnmE%Hbi;ciC(-+VK3LSPg?@JIds;<7|_#h#2JCFk1!>ejKyN`M&1>"
    b"Ua05y>&sjCpl(B4Y*#ED?$;hz%D~6JB#xfJg<X<me1*yaO&|jvD?bPi%zzAl4q&YG?EDmo<VcjqIefT*1rVq2C;~j*6*)x7h6fNt"
    b"e=T?XZx#)#rMu~j+{2Ub*fK<?v>;r85Nk^=9oB`T0v9B4o+eQjW-Ku1Ha3uMxW*A=EW+?Wk0Ae29IeEOWQEpNL)eH&4bWQ)P*eus"
    b"?Z;}hFZWD}ys_yIVp9<$#8Ps!qLio)dTZ{8kl!-a%r5*;nF%aPKBIc@A>^qb$*m;)g>MQB<K$#IfFi?$g!}<*!oa|jpK@QsG{za`"
    b"mZSJ&d=s+}?mR)u4+3O0Im$vZuK;&vV&!qUojXkn9+zmAeoMtoJqUBh&xC62Ch9K5oMtp{=;geP%?-s}$+Ufqlxu$U*?-1_Pqr&("
    b"#Wp;aE=QGBoMiCtP~^Bdr^bA2%w1#d8S{xTKQ-pl`?(|%_!;XVRYgDyXf+sD1GgG@)nHN$POHK6UgeUwyrUJtYgRd^4w;UiCW0CW"
    b"YUvo82up{nBdE>8GZB`KiGi?roSFzr$5cbm7Jr=8h>)%QBFZ~F#^O+fNhJ=^RKQ7{g$V0<XqJ8$Vp8M5$2Q^s#BqCG@-_5CZeAei"
    b"(1WjE)pW5?^LOuzoW%ut6q3FQeyvAbWmXw!UK_nm(jFJ5@Ekat!xX=ckLxU|RB+5NdM_VMoZQ39pG}2ob*^oCCeReavUi{Qj!GZ?"
    b"FEroGlIko)1mrPSra&2kGU|&e0a`sSWR>cgpN<e$nGd*orS_ygu5`2TEJWCs7o~In&2Lc(|EUEk{+g#>B|!EB=r<8~Il$nRcnc><"
    b"4_}lH#-y$saj|!=bh|*E+o*FR2<=wx$%_~tX0AJ>XL+TM=~D(4epKfm%oMNwe~Lhp8#x$OlbV?^eH`{)-poyW%X6wce%5RFsfXPh"
    b"3pcE8y!x`xpD$$Z1K%ycJql^5ouGEHdfYhIT6&VPR{5(wYhU|Y55FSjj|EdDvDul`Q67t$Gc(j#ebQXR(+)f-;go84+NGbg>!)4%"
    b"siD8BBGUaW9&<I1VV@j$-{3E^<F&d03|muYgQTdQ#BL6{1VlL|n%Bx+p>qczVDCUXcc5wqVs#Sj0%R{?H5Q!$(r9akE*mP7ZGi(j"
    b"P}{BaP#j9nngWM+FpZ|2aVR&icQ_OWX|*BH83#&Qy+k|XP!Te1I1q={<fEN&DDiK62IUKR%NvV)Ra>s`(V9CO7PHjP*}hj0FS6L2"
    b"h<c@l<NDFlUU6zI9WmEx#$i!X3JSZ>mOZI9n_S~$ktf9)OrnQOGL*E?>axg|Y##M;H*q>(wb64*tBA8!A-Wf;^6GUVTJ2QlmLX*3"
    b"k?HTBcf07h{8<2deo-=q<$>K=TN?+s$VKQ0iQ2(fYOw;z_y6;SRX7_cTBGzA>jq|QVw!Pp;M^Lg7oG;jt1(szS<e>!Q$II3{{m1;"
    b"0|XQR000O8001EXJZ}B{xC8(Ib`AglApigXbY*jNb1!dmb7L_wGB0UjWq4m=Z*O#8aB^>AWiDfIaIIEbkK#5Ie&<(ssWb}<!v+{e"
    b"BL=8cwOx%gl~&!VT4{F`8OH&O#G#HeGZgXPdu+$VPQuJf^8og_`CPtp?2jMOm(Ra`y?$hb@|<2jM3hSwGb-lj)91(Q=_t6)#C3ut"
    b"6`h|LCrJ@e)cu>S=}XACq#J=H%lK&9?Ku1_&&hZ)2~(P8;@~qEaV`bL>B=E7Fpp&>Tv{Pn!sKDq>A*QC#f<mV0*eh9BC^He!w0o_"
    b">Z4-^!N+3MQ%v-3iKcxds4N6WlY7m~Wi+3&@?;bzINydbOQ_O#`ZoSCEG4phK3_AA#i4H$|IiU22;_J)BF4tLh(qi3LV2_5RaW~$"
    b"bUd9-_h-LAeWcl=oc&9CedVJOS9{l4t<p#@iVA70!D6(|G8y715+OrNbl%ZCuVh3nL$26rv(G|r&!ZHiDX5X1wh>f{O#Bn(SuCHi"
    b"prKVzM9ESrJPLh*1aO>q#2CX#E`g`@Bce3KPdLeVn1{~-vRF#HbjWd3(^_u?-CWSD@k;GB7TL0WP7_L`Z+>0mkZ~w(2&+S>ToDE6"
    b"v#3dqu*6M6idwg$X$>=)`V7_Bw{jGtLG#ayGl6txm@LEJ0^QxC!GPJ$u%3~`R$Ff=oY*U2UKbfRMNV&HYh2>D0C%R7P@<SAUQ8v~"
    b"Rt}R4QfK-N3xN*{z1(9a7FKb1HnAF_+Z8g{1H=~lV-?dec$ox2a5F@Ar=i{5fx>JyomCWarqndYL0xuy)6fRWjS1a0v}#$1&G@8I"
    b"nAfUN@SJTpjSxAIgqn<-<pNCu^{M)3%H<k)<a(`44x#lEWV2fXCUiinxYHUA$}R}IJ?5Ylh;{LE$;(MpS5oAQIwhd}Q`B!m!zMPx"
    b"`L3?9cASzhv#Z3~F>F$Gb%owJ!0gvh>gUn-yYd7VGDBLVAbLVC%R>CD?uwDhXs>ChkLGS=Yvxq5!%ih!SIIF|W_73oZ?U4HGsS}F"
    b"JY+81=CRig2$>8*&(2`y+0yx|biTRfekc{)uPNTqP&IAko2o*;U(37t1_RfI@A(PQ1VZ)#IAaL<0Ge<-CW>lMvP8FUyYEF|TXfly"
    b"i8gO_c$s}G2%I`Eg~{cYg8Nyekv_X8sJhF=9<KS2!2P%|Mc0p*m3|z6!brsj9u1KtlrH`c=65`M=KcYObnyrsB*_Yi77NsU_~o~+"
    b";h%p!DqNB+^xvm1zdrzU(-iXvY6KHamuY#6a15@POoI_DWcN~a;8V8EWXzXcwJWEjBC8;CcwJeRa@y<--|5<A@bbnfI-D(iQERu|"
    b"Vf+3&f8UZ~^CGjER*>_?g#YeB14zPM0391ZZ%$uFcpK(aaHg1EH<kTfv*+#nTf4!kUmTX+^0Lv9y((GGX=m)Ui~CO<|8{A}d5@pk"
    b"-O@B#x?o3TC3->xtIG78=Y=S^0%Ayo$ix-WfA#DepaV-`K}(FDw^+iEtiaj8<{5Q$Y&A#z1zc(~=bI4<Zmn5FX#t%M9l2$z^=l^A"
    b"2T-6Kufgk5MUTo>pqC)OakA(<^}NhfBLI4EzlRZkVZtOC*`ak2Z74h#D7<}WIT^N;?DiRqrSH6Jte0oa?mMT>e^5&U1QY-O00;m8"
    b"03iUaFxroG0RRBx0ssIY0001VWpi|MFK=^mV=*!^FKJ|KWnW}vVs&R<W@%<`E^~HuQe8^}F%W#eUooiEEA;y1n<6OIYC*72K|$n5"
    b"FMHQunjHC13jTO=7fUPFykyzQ%<gP<Fu-CydC49`LCR7#<D{G@1(|c)%^$L}{xH)flgyDx1_L~;2urOUYNMBgm6qJXg(Rn?uPQPS"
    b"Tv8v`Y6IpRt!oFT;VnTpi|K6o2%$ch6g)^qs`09ytTp$NP>NFLA7dP+3BswFVQX@Yta5msO`h&?iL-I<06Mvyx9B+OBC>_5y@S-1"
    b"C{W1vT=Zb9%T>5TZ5K*XlPjgSs}Qst?cI)4dMR_=Lt|sp1Wc~;ZL*2Cz@KujZLitreE5dolx^kr-_-w={X;%bpw@LRlI}$dFl$An"
    b"e%cKq7@aPMzmT6kBQ*L2?JON4?wLG9j@<?1bW4+;Y-4ei*4h%UD9*jxVy%S|Y5W6pI!NOP@bwk_baxM%b5aI*nT~omnl$Sb*M}7a"
    b"*&q(?jZjs)LXV5Z&E8%fg}IR8ai@}RP)h>@6aWAK2mk;8AplU;YfG#b002)=000^Q004Alb98erZ*y~FF)}hQY-x67Uu|V>buMsu"
    b"wLIH$+eVh}`ic%xvjxT!Ly!`6DZ^W~MQ2<iTUtxw)K2VTfk2Z)1fm&SL}@&#%ImyO)ztpL?s|V<-&cQ<FWGbY0(1jSO3q|hi3Os&"
    b"PoM5{`rMn2<DACVltgj9N`hMwq!G#Jk`<JMEG;sY;NO&n1&v6-NU@+KFIad*UQg)_wC(2cvP^=4Wj)7nc6Q?Bie&})F=y${EMrUZ"
    b"Q%Oro<m>TrRor&T1$<5DzhR5$R4g(YL~%N=I$qPX=#oqRUiOKX6`UnYS;5jc+}XJ}fBp9D_#N?yv-{!0U%qvAPRA#c^FN+mjNx6s"
    b"HyrR6XKyE$uiuDQ-adcz`s8$6zZ~rCT#hd;C+E*EFURlRUcgJ&c@bn8&B?p>FPtuMPJ(4jGyZh{d7cH){b&60T^1(^m9LkKynJ`*"
    b"baqb0Z_X4jfMvk$#c4!uT%-T{*C*q%$>qE8^UF8mx0ho6%PfcsG0TgrETG%@yYc(i<L@VbIy-xVeLgwQ%Yr$_WDojy_kV|{0X}v2"
    b"`Sb8@XJ;p(GqRw`YO)NnE1J2hAmh6m(LBuJRS~nabG$>~Be%D>iqnE-B*@{BHwX&I*Qyt^@kRj_kbyV7(_l)IYKns16u$GXuz(`C"
    b"qB9njxqq3Jv`bb&gar3pK-}weNmyn%%Y0`6EI5FL)_{AfAiQ$(IHJCj&{-iHS2X1u<CAGQohB3>-m;VmlyJ%Uf~{S-F#Mz}O;{Kt"
    b"YGhXqtUA;XIUw~qo~aq)9Do$OwFZlyj22~<R<A0AU_UMyu=+J@iC9dh(W$qNi$#<LfN8UZUDGUsRcADcGdO`RZd|KZP!w4_Eeo2v"
    b"&The0OO_X~-Dcm4E@F_Ri$?!0`LWE4cy=qdxJ%Yq0EnmaV&M-C`kY=jz9$}T{e!Nteu2>3cfKC<hr_`X#?SEEtUnvk2)<=BiRsLD"
    b"a+bvSeabRe*gB2?yw?#FZY`}`ML|I)ag@*^$ggs(2O<gkD;Z=Rr!zLm7%OhHKCl_KF1K!nJTYG{XgpsO{QamJz6@?AH(mbcwh0IJ"
    b"jnb5(?{>PjHU+Yc@r?_cxQtU5-w60OWVdDqjwk&|0*97Sr=#;CF6&9Fd$ojT0%Mau)mDhPZ9CFNpn`}PG)Xh3Y)Omk)}1*|KH);{"
    b"o_vBy?wnT7h{m8nfU{sP>Z2JhXjCTDooqRu`l8j*gcFFTkL#)WP__?beU#;DgBeIJci4yZqg>E%S-=t7ibqRMnE2Qwf<Eme4AKyV"
    b"q8QZKfa#YCooa(~(9^eW$I{r6iE!eB6?G}9S8d6B55&vrosen7nSu(was-GO%LwmA;uO@=(=qCUXQ-Z@zCzjlI(_D7VC5!ELEQ=H"
    b"-HP%ZE4))0TvH9+Sy_m0Ct{HgLC19%s)IKIo_yH|N^Ag-e<w_WJSS-VycCvBeq3$SWD=)wF`2kIO=ex(e_-G)`39w5NVx{n5W!A8"
    b"(FZnMJeZ9*3Yzeb*&uB#UpI*~O7cFrIKA8?YPP`|iitAb8Z5*+%;F4saNEh(h6vG$$3t0CO~|t>Sc2&z2ca&4DJIq1z6B3@6N2`h"
    b"BiLEOf&vs02ot9Pc$LxXn64))&|DN4tOcv;kg<^FIT)TkS7#a*%ZWI7jFY?Gup~H6*tl!M_8FRg{X_F`Syu%h+MNWwT}SnEkY98G"
    b"!}m;b(rUE?)rz7Wn3W6IE>U~Cif?F=>!%WIUv5{;ob%C#^b;R<M?Q&xcOTNh{{Dy5>CrS~aDJU2598P|7VV<wfJuRgf~?5V*l-2d"
    b"4uP`=3f_g*4*AOG&#LJO8Io@Vp72-9*HZW}9-;TiQ@^nWd}9voH0-4y&MA2xBqbeZ8OvPfb$T6uX#g!bnwZinpycf0;w8C;W6glB"
    b"5lx!hBpLFFPdu}s!LiU`%2?tyHrsZFU5AfxIJGo7u2_;tGEU1JEY{l)O(}7NC+Mhvh)CF6TPtU~LiDuomvK04Y@37;w{P<vJoS<|"
    b"rMeNsa%}zKWAy^XX$EW#!ZhROW7zLB)lz;1V?6ToDfTqlkX>*p06R%|$G;HuJ;U!E@-G~~af=l~mXymhH?h&N;tmfOg-I~a5j~og"
    b"OPYZQa?L5bjTt-bx%loOH^XeW*l);i01V4#fG^(2Isy$|+{#-tl+_$?V6*%O4(yo!`@|c4?0`lU=P6w64G)}74~PV2vg>^46Q^T^"
    b"F4x}+R;bQhJ{fGMSgzPK0_;YKV*vn|sDU%*lLYlc|KqVYx+A1|;eFJtt6Js*XLJ$9<D{S(_m$sPAm&~JC->G_3?y<+USFJ_KL2;("
    b"z&@jA-;2uSDtA9QoUy^plt;k<T;LnW$N`k#8UDRPdE$Ve>a^g`k}_X3EEnS>O3dIa$|p<Th7OcZ+eE+Aeq8Vmnv#jDMZO?pt%LsX"
    b"fbMz&@+~)?HAwa0?V|qZds~))P|*v5Kbsa%X=Gi=0Pd9u(2Mg)P7AjwN`;xW>*<4ZnbhzEvfK8Nx}vvA(TkB_-xm`=B#4U!bwJC}"
    b"l?>#x0ZC-~8yIQkyc@qcyBq^k<Nn@}{>>+t`?$Y%bJyYzj!vcNJGMo`*rvJKuPnO@upPj&Jr7cvY_#ma+lkm3eWEMat};zQ`)T5P"
    b"Q#b@awvfn-@t}taj8w}gu6QuOd@1H8zC^-o)DYrMO!dv|CWCaj)%N2?alYNS3=@_M_v2Ln0;*}9=4DcBw$S2bFsIh3RgavNS@=K~"
    b"aJB3`W_T`SH#>sA-j=lX`ZEKP`ed(R+j1pbT=gzM4W#q;LFQhg<>EV}@%fN8-!#n?DPC;A-opt23<>$==f5?FfpRL!e8a%|zZMj@"
    b"ur+2COYSiSHF^bM5nso}?Is480S_!DOPqVy*jsfrCtMOL0aCp!(;`lIXtn7pP*C=9VV{xXLnk4F1C>hl)o@<nX_k@3SKO{vC%B3y"
    b"dV?+*bqW6Q2A#%G5owymN#Z+GRxHpXyn&X;Hv?v(vrxTo#%A%n%qRv=*4&)+y=GUiMCyK?tzQA==QPL+<oVcEm)<;!BNrh0FrmPq"
    b"e#&8t4{OVdIJ~;`9lCa8Ob*dI)ECUwG@HybR<4Xm<t)~Y8)B^$d3aaBQZLE^><d>Ltiru#uU<LQ%kdBD*dJI!7+B<C!lT3CXn5jS"
    b"qKM`PqloK8%(W-*#1bhbBr2QF6Kcb5%My$rxQ@5;Jb}HXgq0-7vitvmLz?{Z^M7#XgC{udKa=2^hTtR-)Q@FGXn|jV^_S})qa?ro"
    b"oX`+Msp<Xayr=J5nazazU+{x?n<%F3^b*FdO0X<1UrCR{nF8{NR2n(lLlZrFAt+?mXl$J+L6w&QI8wQyv7&-^pxjOV2qchLVaQ~@"
    b"NU)_?07HR;k^B8N@YbfvfUt`Z;k}M!KnTVMm>>*<6rKnCZzTQ~r|;{*Xm~WhSTHLK^ladjHyRvywzW;<4qBlPy9EC8_Qd}Z`kuEx"
    b"-8<Bw+rWZ+lT_OTe7}pCm7^{>s6dbU2m7Og4WR23NJRp1D4q*J3yg$Z<#e{N=>{0rK^6zog!+{xX#-Jl`n@lNCY6Qa7mzP#%J|OZ"
    b")hlq6qgM>|i)FST4HuZTNxu|*q0yRY2ip{4*KamSY7raQB2;;YTBLfqNL4~K&6OCv;bPQK90Fe+)i=%<2V9-7`hZCh=Xu_~hk3(C"
    b"oG=0XvC2uvx;O-bw>lIOf@EE8nBhX26M<(G(gjOIT*)#LDa8j??0#}|G9K?cijObA&W$PV>iuWdvN;4S8FhWB6e0#*lVCZG0uk*!"
    b"RvuJk-iZKiPe#VX7a2Ly;vGCyl^ew7L}+!<ck-svk0aa<8=uNiYKd>+j9OW-;*b3%dq@Lx0#vC}p)c8T%BJk5hR-dw+&7ZJ6$f#p"
    b"4m9x5>&27Ol7!|gy|BzM%j&j>Y<7D{rJKDa?Vc*+FKEKE|Id(!g2><-f~i_4tJ|($t2H|>7c9=f-b(_qgq=lyFb-pyfclI|rB1V8"
    b"1sL|oDJ8;wTw+!LxFd}Soy|boVt^z_Ihb6yc0H@mX%O>IVAF3Qre~uj`T>t5Wl@4><r-P}j-u%3L4s-%ZKS5&=K)gcT^~nBetfv!"
    b"^AHtJ<7F((qF|nZP>R7>;Y0$lh@sh<gwREJhTzR)_n)H@h@ZzuxEW2sxB?ykL++;%=uZikNROiA^A*kR|Ev5`ViqXa5Yb0cv{{Iu"
    b"sCoDxHJdYSBx$ST19WZmf8-%m!yY`L;BBE1t4`=ND}mI~;LQnm=qZmqBQ@t>3&Rui*X`dPakiWC4jgPirNkp&8O`8Z7N|<{7;}|y"
    b"x^q5XM9Uk_Ql=dZ+p|s2W4lewdzzXDEpKBq99nVNY!-(L6iKHqPZX~yGiTj0B15oE!8pPs4gBe)fLOus(KT!*@PZgCd}a5CY<1g8"
    b"<w;Pz+K<fRKU06OS9z0Q6(lXLo0f3`4s{suWi%Q^iU1cH=LK@RSZdq2t1Q1^ZOAm)76a9WV%3wyGLN~DJSwoL2sC)uwXHo{uWzdE"
    b"Wv~K+b<TqWuJio8hprR;)4v&x2Vku`7qveogcckF;9g4JefQ#mz=$4s7la{(r()s(pV?he*Led>i_n)6`rZkAIV-O-?k&z}25w{0"
    b"=4~DPn=RmfAC$QH&L39_`;!*-0Ri(79#*h`5acN=1>nC*?*AJYl`H_lmI+=2IWJ9P>r~G0a`Oy%8D9qm^l6Z90sdW3LMMcOD&#Q2"
    b"e~$1^KwYFI2Mux+j}z=xs4M}XhmbxS)->mEw@iGJF%cAS-XX8bnMXMD^Ky<d@8PN2i;XzcEz_R;fltXp&2ml;=X{U3OU?&4&kat<"
    b"IE%oWoR#@5vPX|xGF%oJ3s&4R56l3pgL8?>1v%IFgwGBJGf14EBx!t2;g7b5)g1SK1v6>|Q`CnB^Kc2uyDkRK@z9|tz;YkV$f+Y`"
    b"2K9Nd4pjvfKE`OpKp+3HWar|UD(I-oR(Q1z?0yRRGYx5N>(6P?B`!z|+>u)zI2Vtb@_sVNZ-k1qnaz-R69fEW^w^eGQ6F=F6k@Bg"
    b"aQXT-B|wa#8TDyL;sm%(yVo|~W7shV6m=|4kHSex3#pE&D-i6M;^*%>9X*_uM%$th_|eS<ISKNO*-3_~xNS0Xp8kQ}o`ZtVcQM6t"
    b"CkzvqX{XVBm9c_>{CA!2-%L)%r{l}<<onlePtLwqrVOSiXltA*=#rg8`b;k|qm^?xL0dv5d@!fbEZu438StxdXr$eUB}x{LsoS!>"
    b"yLPLs!C}fqthK$cE-`7x(&X0R8DzjkW{x$h(^#bLipfPzn)O{9k|o=mN+WB$@nBhs8mhyxX+HCHV=-#a9=8%LtFzq#?+{<l4gJGQ"
    b"YEIm0Fqc)kS&v$m%tIMo<qs_n4@1J8j}2DVLMnPhMpSiH1*`2QRqd%Umu6Us+9h7ot>G+6eEf#_x}-sl?CiX8csT}U|M%*x7Zbs#"
    b"0kk$p7FitTuEU)TES7V4Dbk>AD62e>%&w}CoGLpPQqQQf@@2WzLm7waBg&Z%hI@nXaY4KaFMIR}<J0|Cq`VsQ$e0<HigTJgCSazf"
    b"fO7$xISC?|foI}t*xyW!o0vfRvX)8?7RdzQTxPk70ajo+2ilf2PgtF?tr)7pUFF_2@@Q-oa$4$q#qnyi_ag9lu{b42^rA30*@7*f"
    b"lEEG(P$a+M*R3`C5~>V?V!eHk&J*f_KQfTG?hX{T_$0%l-q4$QMmFH<(f+|`bfh7*3HFF*Dh2FO1-nj>4EKi7ATVI>4@cfG&|$NL"
    b"WzrG)`fxV&_J(LTejOZyNBal-G4!I@fq0BOdUSXw9`|W<NbM;&qoX!l11hKLRI;?9JJplA^#{<~KN>~DBR(AVXeu!s%??L<;_boS"
    b";dGCR$I&6(?{7j+>!=OafXb;F=I;~?p03z3vkFb@VnaiVy4xeHwnzK%8{$d|d50bH?YG>Vk^_x#QwG-9QVw-->=Uo^_~Dzl1>9P|"
    b"Nb$>2SI#53g+sFEq)dQ3!au+y$G(=oS=$e{3>6r1daDRkr(!yodLF;_GtYfphBT}f#WhkU(3IOaW(lQyS=X$|F}8}`TKLFO?LLMW"
    b"(&U~^M>bn6YO<+vHw!i+-NINF<*uH}kpq!6DnY})*pn;<ggUMB7$~YJ$5N_em`I|Zx^n?%2CuD{tHV-XZ>wMpu7fy1QcTue?aM-5"
    b"NbwZHyJXPkcWL-Li8z0$<5W3uy3uaVzimRm{{VSk>(ddparO?4*9*<z0Bmrx_-^!S{t(|=7k#4mI?h>EFV9_r7|<q!MR{BR7>K$H"
    b"qu0XHOT$T8h(^)h1KXl{7)ItZpX_nx80%;UNK743Y*@4#7HwBq;xjNBXtHU}VKwKlIVaAh=4~``RP1wiwQUDSccAZ!YjohAK)V2K"
    b"D+^oe)eNZiuBtvxvI@8V#W0?6LFB}a5KlOH?K7yB^{jcy>=U(K_VRL?2Uz~+N>KGqSjCEI{h9KKL-gB|JRXuRr=-8Th@*(6x?Yg?"
    b"{y=y?{(^@nD0Baz2vC!=#E>=Ej<(7+Y}M<5&2qR7`5mb*B0nYC9b`kEA>LorwI^5@XH#oc$sGJ^ZMN;UDx9f{Vj?hA14qp(;tHx%"
    b"##WfT8E#!UQ$dgRXR~S8gf6RP8fssZe@K0ab_c&)C5r!i?lv^_rdFsZx;1!?1H`l!ufA_^q~s`B<>Iz^O|>-mEx%n(8Ty&>miZ5H"
    b"TDThffj~M$N~0+!yL3KQlD0xwmi`;UT0mB$m-7pw%fbMv9oHv@YHJX+a82BQZH$8-iS~J@SG2i0v$@}Rf-S8Y131rlxg9J6W0Cit"
    b"fBE@8or(|4s+VfGsPb#Y%`912{4_*)RZ`7CX?4|Rz)N<s-YvB%hXziv5b~|6cN~lk_V>M3xr}ZATWWmtjXKZnKd-=w=BbNF<h1TT"
    b"^WR>eWwvGCOeXM+8;`Dx0$|!wCctGlK-7-&NVluCw!Hl>jrKh-_~E#k0w8`G!YzUf&WzAWYnENXCS>4oxPpLPa~`nTqJYBr6<Z`O"
    b"#p%)jAxNR5090dZCTQKEXziFoZ(^SG6|7ak&~{H<q~L#$ra_MH9t4cn<uEc{WG-~?=$;4<ls`rcY!Cr5vfjQ>jPlDSGOD`+MoE3u"
    b"F6B~7+BQ+-w<BaEuU6;*4{Y<Rc+J}Z>qQJE7*6_#%PkuBRyFEkM}Ord7oOW`n${^t(<jx9rS>=;)x<)8H6BBbP^(YneWL)zJ5#+M"
    b"8U9oN4(+rIlsYXhgJIypU<&Q+NxLfwHJEuzmJ8v;X-?rt2q2)7aflVxZ)<5)9~>K`w|v1paqX@n5|{7-LpEY3ct1nOZcE?kV)T`&"
    b"J)tSV^nBh>7u;v5h{^A5wIOq;*v82;tFLZ+5+bzc{qAln-0H4yy^!B7Z3z<zZhvOIlCfo@S~ohjFlp<ahnVvTF@9QS%O2E5#IDd="
    b"|CG(xXtuPMW}*igXO8Jh3;F+vnP!buIf7ekAroD3W!WNhOfkA`)%+(Iq~el#X48gN7sCY6P1Xhg!r~p+2XDHw_8`eDa>LGw`jsQ2"
    b"=SI8KAV6i32}i`<af8Ljuf7;pT$G=ivTPY7&IWLmG}&|ytc9gy6SunmRUdrJbxNlL>p*D84aR`T-|7NuL&WWEL=$G-1B$8Hy7l6l"
    b"0pfAW>dOKWwoBE&A`r2iK&=~%4+mgWq-dKdqdt{P5jNEp5wX!q(?1O#1zmC-iS4dnYpFn{^9A_4ulcnCI6{H1gTo{NY#p%w`S}}L"
    b"9AWEK&#KpNkh?bEwVZxit0@Zf4Hg9^QrxL)kj-in{@ZFvP^RGmT@J9A(EZr<Yihiuy84Sh5T<_lO3quv1sKiFTgv$Lv;X^FQrRqC"
    b"Z!p*mO6B6JB)ERlxw;Q2JiB9+=T$=Y7=03#V+nmwv((N>4YW4hHN=)doF<H|<Xc(lB(Fbmg|PGgP)h>@6aWAK2mk;8Apojn(ZcWn"
    b"003bG000{R004Alb98erZ*y~FF)}hQZ*yc{ZDnn5a(OOuc7;=6Yuhjo{hnWO3mLPwxN(wo>yie>S{Q|vmIcPZ1fy7IN7Rv0Np3J>"
    b"|9z6JIQEuq0%Pmm>D|-4^JoOihwC4~ElZFq3~nfL%~FPP245d;gXviq2pQx=qwI}F@C7&InF&d9NJPO+bVsCCAX3m91f@mt2v=p2"
    b"3yyH}9g+=^F_Ds#Ksc?pQf$w9TS1E)+ql;Qvl!nM8lveeT*123h@8Y^*n!3tqeOSZpKMf8La9Wh+K{A1PV(5v{%EuJ@<jGt*4gF*"
    b"c@2m{S3H=xgHJtwULnWO7Pmr{5QVdGIGL_ma3#zYs>3ATlTyKFZzmMe3=cJZSYyU`l~V~y!Lus-CSq4ABzVlUK0^r%77)(O>k{72"
    b"s~v-PFz%i>a5epm*vfZ`qo2nvz~s$341XB{wt~w=)#K>mtzn$Og}V}RdioBo%YWX%aa+2^oOy#j*|-zpz*Zge)ML`?jEk9{&ak}T"
    b"ZpYiUg&(Fbcqoz3*dA*Eb@I{O$@#fcsI+7}gOuf_r(2vm0ZcRVbNp@OtHCqL3mok7LJ^rMug_5krIJ`E8mEHm#cS0cHhjJhgVY$1"
    b"d*dPW@0e1y+Wm5Q1zBG1Ht_BKuJ0dPIk4)D&W(3q7&_Vhf1Eq%Thj~c&_8`^GEX}98&FFF1QY-O00;m803iTt7-i#M6aWA!OaK5M"
    b"0001VWpi|MFK=^mV=*!^FK=^mV=*!^Ut@1`X>BfJaB#&uYjfK;lHdI+U|p>(MYJr*k2rp%vU8cO)F!*BB$L~!Oio3Uki`u}>PSkK"
    b"*3tg<>&A<Ck<#3kW6i`Q9*st$(JwS~dP+Wj{Lg=!yiX#UmGtCYOtUJPCbYOFfBE?S<ZLiJ$%~UTtY~rYA4wLa%b1eR*SsvF(Re(G"
    b"@-mqZW*x0gR?X==FE&_LSKfx{V_qcHY<{m5MzbQ%a=m0)Rs{`>MhRdLR(YY9L8~Nt)Jv)v^o#Eg4o*+W#{{sWQJ%#lO7rLkS<oWM"
    b"<B}BlGK*<Us+?3aN-`Q2w5&*yRrHY-1M<t8kE9Iei<FiGst{I~BHRs$lgFeA(*gMc9rI<iSXSiY`}ZVNgOpE670s|8$?|!Ug(;~L"
    b"`1?rac}&xCZ~z#U6<se1vV<Wo&nFd$7Rw38j@*&6m&3D{H@;>eEhmd)P1CyZ=<?!X_{wOVmC0iU)5F$JNnFhk=GA$?3T8BUoK;XV"
    b"zC3RnV_JlBT94rj`$B{LLIZnqZ~#lPj4JXAqs8+9fk%Pny#pZl8k%C&L!PH(23=v4X_%Ij7q9XJ(2rMP7SV1`fWb#JJ;c8^subao"
    b"{vEG<ErubdWK6E*$B9<TJ8loQHM(DtIdA|hIldHrykXqodMciPM8HJAl29tARc7I$oaIPdQ3+*LSYW|Wn{TnqGUNv}WplK!>ehU*"
    b"iBj4lY?(ANBvaBo6kvL!pw+U-<d`*Cc&~5?Y)(@^jp7s-L?8!4?8bm78{I1W$<Lo^@^|F7cYpf=Sbcc&4|`02Cpy;<MGHlL1^z_q"
    b"HR_Q+k*;XdhfldSk|Jkgq(~Ievh1qwd^#;@6>w@kfjFT--FOwIOYyCfuqK|`9|;J7HIRgZ1I{=%>2b(F>s@7y=n2cJC?Oa1HRHPB"
    b"O>>`->eJZjmRzbvk~;VIq&vEV?Izlska4fqBS(TMO;ED0VoA66rN8&~pb2T042;xRdu7*h_LCa~IGV4*jnl~43wq@ixT>V)Q0Km("
    b"<St{QxP#bRwG9oB2YxKvQ9;+_PcU|TeGUCV$kPceioED{e#^?`Vv!dWDj6nGU@ulho^~t})YR7I%87mtBAOf>5sf2E6twMK&XQ@x"
    b"l!3_~=3q*UNtQYy|5l==%Ne0ZZf`j_;Etc9uI39M`9*7XV<FW>>V|dl&E1)<CS5)Jw6*2V&?n`K5Cn;U%hoLyh6bVWBP|11{V*%T"
    b"s7ipgAiOv8hdjmN)#9e^6c$Cexdp-m<l>$z3c5=2W%>MkG75<K|8~o}DUnk~6DCwjR0#o@(g~Us;ww!u`mmg8EpALXn1*FFNeb4-"
    b"tmcXX@Lo}_sRhVzHFCbQJo^_da;@ANrg(gq%)$~C?Ra!~IXb%>Uyhd6U<?;I9ZSJQ;R4oxP6Ykr<_=^<Ji)2f#S7q+ViHqR3K*bZ"
    b"1w3H1QlUlp5_kFDV5`M##3M4z)0h@L#V6N%&AYrDluzfB6%3+s)d_gtBrmV8AHaqyHa(L$^lqypruig<9g=5_y)|AIWYIxX^SFd%"
    b"ozjAW$-~IA4<wks0cEw=6Nqg~u$iN_Kh!753gjZP%GILRD)zz$FfKqK<qMi2y&_7c37FBk+~Z?`{OGX0i!#8?5vD;(S2X=S>(osR"
    b"Wb__rFEbGkz)0X0K!YHRV=&{(;9*k%MhumJNi74UoDM=;2b%zxJ&1=vJPP8mIX3VXZ&U=2!Go&X))p$xq-&ZJ!YHwg5X4(2Itaol"
    b"iAZgJbB2v(Vex`wV0@R~z5{2Q60n2oJ1b#5+1rY}Ey5y9Q!veE=BHH~(@rfbO*2Oduy1Sv-%-gj^rZ#jSvi~z{yh$k@efB>bgzpg"
    b"Wx4_!*8H9w*YKQ?`M?gHAC_`Qn||jJiI<f{<u=QY!(a=PphuG{=>>2G;6#Y;BL;X7hgCR1u40zndORA^p-H+!Yz9J*31sLczZIB6"
    b"eH@pd2t)5;>%4wnDGb+C1dPVRVT9(oiLHbFEn#iXqMiW+A6twg37d>TYqH)k03WE5dad6l_vCyy9J*7tx3<Mn+)b&!jlo}&4*u<c"
    b"4DT?+JMP5TgZnoat~<<HL4h?xQ|i`6U2COyRyBE`djPl4lV1n`kW{dq@ZX-oCZ>_ODYmuZ3yXOz%lGDf*Hx5`nx&FKns*OPb&Tw)"
    b"G%<YeIc>^GR23;$eq(SKj{KxBAM7_<O_B_uuyqA{&SbPc*tRd6P(#nz`KC5&CWE8U^obxonjn-#Oy>fbY3x|mj{RbK1?IM}TT3~h"
    b"4Y_*&kN0C6OMd_d$9Arj9%7a+tI1m1T(WFqm8ltkk`z_m^_Lq!S~0*Zqv80hr|)000l1^1Vb5x}A8hD49(t6?R#Pj=oV3=#;V;yq"
    b"?VRPR7pd>p+WSU(XJIjiAq|@qScHcU@NL8V>+x{EJ@<$9lb7kZ(QI;)j^cz_d5*m1=Fr-f$;{>i_P`ar^sIPYeTC~izPRu%w+&8f"
    b"X{<6Ly2eNm63wBsHqF>OPnQnX#@o7H<43eo=#%a?a-V`M!fK}Zg)16Wd2x$I9JqzdyRzIr8I1)`OvPb`wLinZ@-lXOGo})xxdgVI"
    b"npn-sJYc=Qh}5AuB5UP{5KYQ3?O)?8)&cmB&&eO4(VcC^qg|w)$2D<-GpspNw;wOT497P<B60^|%qFObZGO*ya|}z~fHPnlrppP;"
    b"v~m|*JMmd2|DxSq6AFVU%}c0vtJ(HpZT54I_@-rkBVSeeWJiV+)gqA0Y+}EDdh_8e*)e@lpz)A2HfR>7?huMK3%W=*4KwR<L_nd#"
    b"Hf9ZbXh4X!<_Uk*CrIL?1m?_OlhC+14u+51CS74kAO%pqpfm(?^3{deS#2e){aES=5G2F%mwwHPv0u+-laFAEutXAdO(utzvw#e}"
    b"5h!z?TKmd1{ynCNP|$)9S|MoYhF!+@y;@EY)4n5T7!j<yzYs9{^*DBvkj?rV2Y@~q$}^5AUr0^dxAa6A-PZeRN9S=<XRBYoFIUqn"
    b"*A})f7D2#(8o#_(0kByPx>X!H>|+@4NQ5FjR42H%i=M7C)IR?3;oaZ)Hm;o<qHHe1EfMAWI3;!KuIbFaCddDE3{J@Lr{kV)EasDV"
    b"q(puCl9f;LSjiO!ycXZ&q}wFI+jT_?JQ8I@U<aZgM*hiU0y~Q>=>IHfSxNaIycdbW_TT`pBJ(iGy7&?nk5Ry*CNJ<~B`J=0VkJ3b"
    b"hZ6#fIQgrJjkbBdf~kbZ+iZ#E^Dv9w6pv+>gJv-86E$<)ClAZ`k!>|$8sy6~#qO(bXWyN^y7_?9$7nV-J^yaEWGX+)!KBY3XvG`f"
    b"kxrJMU{NPvq5ny^8p&FiYX_7nQn=GLE?v`TiH^4%{L(*onye7Nx;YN;5LVF)247%oPp?GWu!kONW4c{x{W4z`;L5TQFTS^Ge%+js"
    b"d<dEcOkP@a{YTGQ?`dAZ>H~3(xKsh==Ur`?siY-x5W%=%X)J`|c#ir2z58xKF;AcXX;Muh0L$#X7x!J(9ZU(dA@ZsC?76Xn=FRag"
    b"TZJiDa-aV4=g$ITTTk-&+!1va%Ev)Y!!0~MSBExQ<&amRdH&PuW7!=>yu%d&<0a$oK1GML5u{mA`lH)J4te|cU)v;rXObkP*<&^9"
    b"*bJaJCz*$jf^kOejPrrzoDiOR^8CzOawvGRB6CQ%joxK&VacAiTPr3ia#yC{WzB?Dh;w7#6a3z1imWx`2YqVd5Q+uI`JBeOn2_Fv"
    b"&{ogd##OCZuwOJ7EEe;QhP|n&P|VkLDD$KA$M~f*OW*@|c%grymg1iU1x-B3OuGmx5|9wZgwL@KofdY%lPvId=dm%ZyZE*m^N_b_"
    b"$D`hO&gnKnv%={uRX#rrfO-^AR$mnba=TNQfo|^eq?Ty0e6I6#zzEzj5ANB{k_pJw1=ayYjrOB+D6WB;+QdYnjx})CaKrz|+@!lY"
    b"4F?a=@<;GMU?LNtiA`AA(WL|%pfP=UFC_D1{k*k=XnnT9V8NeTIrt4&UP(`N{g$A;mYCCG=7X|^HRo5A)n0Jj)ADuM;o5w;c71i$"
    b"5Z7pl>RT|fI3lczIYV1r6?W6409$WLF=flZ!paC@r}&=!1qh1DUNyO*yb`!ic=qC(r7MXOUp%kP({vL0h)~d!h9#YFlE+RoV_Bj)"
    b"|6E~a8s|-6gz$tqlp9zzVTozBif4%fPvCh><f*&{==wU#pLEuLnkB%T-9y9V0UuD9u!bq*3mq_90>cKJ$?uG*`yvL|Nu!_YdVi;p"
    b")z=Xp->SIva$%a<*u?k5Xz|&4aYy^ee{jH7sG23^geNP)GNqI*Ca6TxuC^k5b1}0p6X}d4Pk#XWN6Q;LB_lj&*%?N7|L*Hs*ZpXT"
    b">!V9?C@2ccVAI93GRWY)9f1cl-=jSC(9`uXuwAQL@gBKLq}Y_Lfd)AMg2Xec9(jN@_|e>GH;b)@NO*X_T2h7->$(rG7$N{X)zR6-"
    b"F~DjIk62!aay{nY6``gXApMz65^u2d>}~5L>nK|v83~VfQO4l*G{BfOI#{Dd4%0jcfGUy_J1D3adPI<zyU9U{779AHK+tB+CqAdA"
    b"EDe{((LQ~7uM{J=BLIc@IxMAw{E~-I4jv1hG%tW7DX<^x=M>u5Ao(fxQv%A0X9t6{7U~4k48Y}y=%NCNNHY@WI7kVC6uiEe%m5P-"
    b";@EWHh`_FzKFr8aTP&K^RdYA0p|t1YL7#mhA6q9%`nI*?YSK^Vtuq&U`559&V!S@;@YpE+Qn0n<T6#}Kns#Mv8M#3HVjgKzC&smA"
    b"I`<X$Q#_bCRi=;^@c+$#G6rlJ!4)K$R+nBPcdx!}>{-Ym*WbUpkWGV{gE~@~&&}<bmCobpEcSZAj`y0|Gef>^e(4v%A^_5~-p1gb"
    b"!JGkiv~j!$`S_LmAxiHi+?a<qU^zly>eZMA#7>&@^cV#i-n)9JQ%n|?g#Xq7o=6Jj*-H)KZ2En+Q)M^u%-xO~=5};9EI*t4Nl*8;"
    b"0BsL!S^Am5B5zo3oDA-j<ey7a2^6*nMH!nEEX8|Kp)lpQD3A!I2xS^X8tTHz7m1MKOXje6>@;PsGv{*|iRc%ui{o}mawwI^WE|*2"
    b"6pX&b7HSAwmWakUg<n4YCY1}Dh`K!j4t14^Naw?{9QZ(eLbqF5StKc0<2*yvg_ljDS(pJtLA;QS<?0(X2Wf75GqmwBJ^hyL(WGqr"
    b"yrh9`8d<KT783v>H5ucf5o>5{=uPNq+dG(BCbvyflDeD}!?<ZWveBXDQuZwWvYskN`27PhI0l!BU=)i!nh+Xrb(cgU$LI*ghBw<x"
    b"e`*_(p8@dPN@As&HP660j+%$%554n4!<tAu<#_ij@s1hSunT4BEiW85GPMqh4Gs3h=%USo_*<TxJmrN<*XM^nKIcJygzR8l2I9O("
    b";&>tv59AFM^Tef{+wjq{;$_O6S_YAi7!P+*00hb#mKJ`J!pt9*RfYL>Lb}8QkTxR0ip$+yuuAC2*>ValOa8>Alf37KQ5trp;|e1W"
    b"*@o+vNS`G}tUY-z7_q);idb7u9l&<e7%(h8+_8`{La~dQf(m~Hcb!cf4+>H4!;+v=f%2XQO0e>A$u1R^DCsw_rTHNZh{WZhojwwy"
    b"+UGvhLmo!(f(v-i%*U7Gq3bv{fj%@~8xH+GG!S(7H7Vv#c+qj1q+n>4Y}d2%pcS6vEofNr3nAc<P048Ytnt|u^lI;`2iR)b46pX2"
    b"jbC!=4`be+GStxyQQN`ltPUtXK0iJiGKAPwJBFo-q5!vE9KYgg*^qeZ!G;GR&gl5n@`f8;6<SemzK&#|;s@QdLet!bq?kM;6%+Od"
    b"o*VzeA)5co{q_;Nw<Mq(-U&^s-(J~=$%Jid=L!3gggXHO4TMa@q};vO#d@qHVWv3rBwyp8+{xYDJr(Qvjv&wu7TQNW=;{)D-pNDA"
    b"qX@OWRHc3P%1^L<?k8Jq<#R93!Q5fA^1gmpwvV0`CW$b1c$SvD(&6Y%T$>#-ol!@q8r_0YFn7Rcy!NL*0=}Lw!i-6g5#k0R+6LUy"
    b"mUBz`eb2>5PtZm<H0ar(Kcg;K-xw!@($%rOJ3a2hK!gh$gm$2)Von|?GPKteFp`n5R<B<_x8wWEOqu6KeFMEM^Hv^BY58V6(X2t<"
    b"S=}2G&|b;>vsO6##*lW-WgA1y9tlVM@XkJE0~22$rPqlfsH{iR>s4vne#H=>3YgV!Kn|#EH8IX>_qPO2wHu`(d$&#-z1EI1nzxB_"
    b"p2+_0(O#{R{H=nWJ@hqE@B6x3ZV6JZ-Z0+4n05sJM?$eOY>Xh%2YHvM-xqqvxL4W|=)m(l2@T%cw&DMC_*o0hv_)pzYz5|t`)O|^"
    b"G58}4PHIC#c)?9`&^-E<(Pd5q{Mki<w#BL48JQ#^lEX0#yy3uY&q(GtFcVt$3}>EM-FC+`S+{emTTK1k+`YzuSl5S|r@!OAj(p^f"
    b"GHzP8%|g3M-L*>o+qq(cvT$_y^5x6R(W?f9!K^*s9g+IdRh#Tq_^WH-%~G&#X<Zoa-#M707HROVb_qu97ZB8&_lHZ2v+#JyFa7ci"
    b"Jfmu!M1?#jzwa7jxd{&BL`#9_4Vbgqwe!%_(fOyhpMQJ*g&&^lfxSAb*3RhVM67T9Hy*aDw(2JVY#`RJ1K8E(<^SE|C_Xe(f?;^P"
    b"o4hQW%Ezs+>#KiecVSfd3ddHd;_S9@G$TYKetncz7s?~M-4xM&E5RYIy9??j>SuFoZ%||%8zJC3wDzirbea0#TVJu*rp+m;$XwXh"
    b"WC(WB86RW|Q%0!z&mHj7Y1kS^goQTETj$8lP|VQA+QHK-1cq<KUHl@>_F#MPzfem91QY-O00;m803iSjWNE)43jhG*Bme*&0001V"
    b"Wpi|MFK=^mV=*!^FK=^mV=*!^Ut@1`X>BfZc8wZqZ`(NXdw&Is0~%%5&DwIG$p(AdHtiPI7n<(j4nZKu5*-tjB`+x}@n!ShZ)W(G"
    b"<hB74ku$^LXgE(Qzx=|^KfU_T!*`<Kwc-!omb`AoQgC_9-h6uZaDFs>*vN-f-g0?w-IUvkvqq_6mZn+JD6wYAJqACb-fUY|RA1Al"
    b"6DGOhZB|d%1^`)+Z_KFKwv&MRBAp*kFIn4dGI_NKF$h|z2|YU%Vm6X@f?sF6&KDI2igl^7T&{VksbC8v6SZn(CV5^?7{6(Q(X|vU"
    b"k7zIEGZaHF$;(nsSedtZIK0Ncy+yc&kP99PsM&ORCG6J0_*#!c9fX@p+D5M$?5GO!7BJZR5=f+(sGZ7+R#szFOP;AVZ?~XfH%upN"
    b")n%fl2OgAprgkuoIq9?8<T9@+Uiky;;mvXN(H7pQ_}m;nJbgFm!b#bC@fp1m%(9yvVrmh)2vIG@^p`#-TSRk`e0lHigs|5_a#n1%"
    b"M)f$NwE<S~iWhCB3U<m8XE><oS$fG%Pgy!WSf#09m@6f&YI~Tl#4msF!0pthr9H=p17QrcwRWJs|9#%hBSy&$cUmC%m6h5Uw3Umd"
    b"CypqvM6Nas1Qj?u(ZsK0j1zYCsOmc3DfZ7~(<okEaUDz!*@9n*nkdL?mMpn%;!7WgKcR^1*Hbn-SWHj)6khDTBvy7LIOw54<UW|!"
    b"CF2#4e_tXq|Bg@=5R>8CoArl%DXr@dSNKDQb9EMqra4a!R@3P;olW`lFj|K{%SN(9)Gfc_k_kAg=?Of3Wsgp1CfLtxHe6+QHL>wR"
    b"TppsvF2qmI*w4r8*(D0=qpF8T+Pr6<I#w?DO-7Q)ycJE2)@c$C{v2U)5s5aK2|JPstV1N$OaQWJvLSHMG%cwD){-XD>0{8w^l;)i"
    b"FSaW4$t3YZV&IT4+9ha6F<8g`B*+Qlyith64|_~dO-V5B^B`rCc-F@)1APWwwy||u#K=nj4iZ<yisW>oQGR4-iHjbwB-~oXxG40Z"
    b"ktDxGR(|YLW5kyXDe=QS3R0US1vO0LwFq}Q2%PZmAY+FNh5Rd1&9c4DB?rT?hmPP@thwyLfC-m%UO8~gX_<pr0_yQW>6X;%fJf25"
    b"Hmc%$lQl`Wx?E>D2-nn^(qfYmz>YPe5RLjIY#)KA$dyWFdeu1d#jfSL+)5seFxLle#qDo9c<FL+1zF<TqW4Gw@%Qs_uQJ`kW$+r`"
    b"k;%W(h&X$Z#Y${+9{ui{+t<>@H^z+Qu-0$MzQs^ej`PYzEBRkrj$trjQ<rNU6dPLTrg`zz+944ino8goXc^k3_{tVdE=yC#!d^mw"
    b"uq=m6sCIR+l1(lC$EBh)(ynZw#7lPm@r_<}<ckJfF3KCM6n!lLb1Vc`Gx)_qG{d@a!aA6DG+*;v&FlamorUN@x~H_TeM!H9(EDS8"
    b"GEK=zh*~L&St*aWHBy0qtJxh=+|qEO3GV_*khwD?oyK<-Z&TinRYAA*g^dQxw&vwWHa6s4NZtkHksQ9ZHMJZy2DU+%PuR^4e*v%-"
    b"s(?bU!rv7C0J7Sy^P(xk68YjOa;XZ_QbEtLx)x=-3P=EHTRKGR&ZN_iQUjM*biz|qd7&X_XPQt~q%bO0d3_b_t=j-V-4MY}FKC-K"
    b"uOhPNhHS&7Xvz?!Z4*$~#ZW@BhGCS1=yk5X;uiGW4Fw>$ug?t1mdZE71pp1%z!bFtk4`^ITbY}h+I4bJn%&NxLx_uY<khBM{_bRS"
    b"b&AU$+12`-CSEUQ73^O$^-^4AZL?u!xL!kH{Ozht_~IQPBS~O9i4RkOt#%_eHV61F3>2JRj&cgpfvZXS5`|^V9$})AYb*=6rYdH?"
    b"HyXQx0A0B;uJtDrVp2p^tzR?mr*d*yds<CGQ(P3nQ;SIZn7PHwdpxnP4w=H-to4}Gq0#|v?r;(3n_bNLW``>yXi8w>i1EkM;w<E)"
    b"DvwhY(mO~>pfrNb2^LAyf$=8x>WYY0+Rq_6Cwde>cMiG>pk%IY6mqwbGSiOYlF}qVnfAoQ&e7Gf<h3Tz_8hGz+ins&k25(${-@CW"
    b"WlPA_Ew-?35P0#Ym+$`7lMW&8&wf9Tyj#1q@2@<E&p@X$D~8h9lS`z3<AJls$Il4%!ox6QAn1>C4O@{9{2OOo8Z!Um{J$Sw0@P$g"
    b"O{GDd2faEAO6u2dUyW4bs)2%OnQb?qGENLJt+NO0{)$+17)djcwYv>Zu%VqzFZcP`9xvPHV<R3GShlh2-l6&<jWpdPI!{HKcECW>"
    b"4yHBTS16&a(jA~vMwv7#xz#33m%Tm-EJ<R{$(B`qmDmhKwW+Oo4OiP|qFZSYxz)~1cac+4`bu0Pqu?m>wN3tsD+9<2n<WI_yy7wn"
    b"vzwxBL1JE&iOX$tE_BM2^%9r=h!4W^q7@x&fYVWLq!!t^YtKysCyg8t1gzn(J1((={zr0j_Wteb?CituFW#LcWV0Xse4o90`{68m"
    b"@#pK;XP?iL^ze{%qU6oMS6}}Aspqc*{`lt?3pT;bx-1%VYy+QliWz$B(2m5n?MU?PNJMrdVmlJfjzS|5fsu^ZSBah^A_EJ}L8H7u"
    b"kdcYl$i%?NR>;&GH+d&1BE1~svAwy^XTCjobMEtBFT;&yy^)-^KjRJZ-7wqfT*r=Ds6jS)i?<ZUHk11l-lEg278Yr7><I5i$Su}j"
    b"-!8f$w5R`ms6`Sqv1g`L$N8Jy{DqtM%v*P<80mB+-ivew7)3e*+ZXAmv<@R371=J*QLP<>CoI>4@Pu`GRKeiQcBYemP$TRH;6aga"
    b"i+Y;)PT?+O3(ktFR;_Fny2GzpYoJ#30HLGkmw<dNmf1pLo#Btkz$ggBP+96I76Pc&9q>d1iJm@wV$aUNg9>-RJ-+!EScjonY@uT)"
    b"nr+>BNv>s2Gyv#QJ%S8wiyUU3RM#@v&qil_m=4K)HiG_$;_gu;YQESmu>+!;+M_F8FRHIIhq#u!KCxFOpYYu19%LhKc*VfwR?yWi"
    b"8>yjmnR1}m$MaXL=`gbG=q|<HAF{V!o;;b&2UjK-A)-4I1YoC#&(1t;H%{wx(|Hp@sNvjw>#_txT>lcnY(3et<%B^yywi6L+5;zJ"
    b"T`WCr=<lw78KO0R8+~Q`!Ec1-i=h7gcgIe{?-V~M`AKjS(x}n|!02XxP5@9vQ#JBra5jK}ZL;9&nCD}m2m#CCGH)A6?KD94w9!zF"
    b"#vj1P`s$HRb-ceG>#IkX5Buup$2t{$vz^{2Nc?qRUpqarI%uoo53N)Ep*1~NJ)izypB=S!qk5$#FAVmBQ11^j@k69`CXu*N98!MN"
    b"$3k;KM~bBcvHNyu7m?YK>)k%PbwXUEmv?s)7J+6%&=f%9t{8mJhd3BX_gk><aU7O<i_yMMd!As!<QE8q(1vjcodt*8v2>P9wYh8+"
    b"D=MDX)sB^0De5b>sPg(N4SX1dinrZLURr(_i;vhxKuH~V6{|TfS=}(5Jek_97ft1_sW-A|8_)wQnl%Izp_=;0yS$bt(=q%s`1ce1"
    b"wrXzWkeI%mf?IdFWFRKjUr%ZDE1REK7(MVasy=s69C4%s<Ia;nSWMNhCo~5yKP0#g8UU-GB#dr4VvvMUxlc@Wr4hZwZ{|w#0-3sx"
    b"wD2dcB8W4&olrnoYEJfx5EPYAnN+4VrI&*@2Hv+m*00nZuuVtUQq|HEYJO18fP8K?KqVyh-!rtRvnk4oZMfrh=&crh_5Ul~`#(@i"
    b"0|XQR000O8001EXIyUXCdjbFemj?g<9smFUbY*jNb1!dmb7L_wGB0m)b7L_wGGA?FZEtdUE@-V(YfsxS6#brGaR(A4D;cFw3DFQ~"
    b")1+w<NNCffNeopcxdn^FMz#ZGz<-|~jpMWw?d4DQ^?jUk@3D7x;p^GQ@97CGkV#BGm&g>IQ4~k;>Fgxke>Y6INGqaHM4PvQT-5|P"
    b"D=>;SDJ!a`M97E`<RK3Xg;XVFDl}0pl|WL5HtmJ;0&jbccUUMc@+c}elM3gz0verbe>7DvtBAawUJ{9L48!?wG_-57-dEC}&Udul"
    b"Q;@pLx%aA@Pj|4+>ymRdC1oj4$`<6<<&1O(nnJ-T)?7TmV+4BX9vmGx&Y4MaI90jBKI!glgWKyJk0dv{$LHU1ykY#Fc~@=HP^GSk"
    b"7No{z>>X7kW$aH2HapNTNv{}|P!oBh<Mzf0*cL3f^m5#hszH~$y`wXT+t%dA;WW3l+A5IsE(YNoQ#eS1QfAG#fY{@@d{C~W+huSt"
    b"fx*D+lU|fr4&T$UM;zNq=Pi!355pw6NFd7~K7_aSm~_mZ0W0mcM9>SXPtThNou>YU+EScZZYrcv9QbS|QR&c*SOCBzn5={w9<d$r"
    b"7Q}mvVQniVhRGYNrE{0}VzsemscXUSog_u0Ka?7$C<GVr#y3V8Rg_ekbqOE7yg#*S+elVXtWHP+_jT8e!j5BkF#Qf$T!jW?a%e;~"
    b"FR{{S3=rR@;e5kfTi<J(o4udm!dzlu_S-+$cEA2>^xI;KWFhemwm{Vg<~rc+pWPF^<Ftf(K^4CAK6`I(>Ai+B33Zxva(H_36!Wzz"
    b"{bQmQZAkNPg>6v3D9Zn?|3GItFm^)B^FVL<CBSGrUJdO%4)aH@Ri@t!2JR<r2d#hUUr<W}1QY-O00;m803iUGBJCg43jhGk9{>Oz"
    b"0001VWpi|MFK=^mV=*!^FL8BYY-whBUt@1`X>BfWd6ijRavQl3e&;C=JPmD%l4yIARV`B`OSI#}mQ<qFFI*OCI0K4U&))(VN-UQS"
    b"kfY=TdCy)f-3`niNzpc|Y=J<dyV2;MuR+fFZJ9B<lI%+6*VE|*(=w5vkt|xt=!;?DeW)^HS-xDVNQDVI9gapvVHvZxAFhu7`Qd_v"
    b"#z<?1obz5!rA4kS3-x^wY9p)ftI(_xwWz-SZt|=e=cc#RdCH2=A_?=;H}JJ0G3BDrc_fXgXEycF%CuOjMD`q;C{IDM6pK96amCC}"
    b"I*LTCrATE~R;wRj;v&zi&J(YTE;AA3Mx_<WKPI=60lU4vz8kRVuWxT|uP-Lksd)GC{QY#m7NtsJk>;^X2DH~iG7GiJ9XAt&+KN<Z"
    b"S+RS2emm{;dQk$VW1m2k3$%66R-}K{WAHIn7KV*k5OBJj<-?FJfDhQo<EzQ&=l*~N{QUE&xPAY2%0@rEJ}Ug$>&yOtc+{VOe^#-~"
    b"naWsR*rBJpxFjCaO%}DMPxov;&%z|X2kQgr$D4Paa<a?dD$iuU-=qDpTrwe4rmPTwk;&2@jgD6qQV0EEXMLD2jMQs60H28D_+6M7"
    b"*>AQW#abC<WekRy&ATg6p5$6ALM@g$OeIjDE?pYD{O)qCs25Fo3|IyvsKqA9!?>lkTGA5x%b4+4nIZ`{oaLG&G7H-J_1SpbOwwJp"
    b"xZp=iTk5QyN}_lG5rGHuQtKtFYy!%BksDZS_|0}?&f97N!`aCkNVO`!&c=c(ng?Z90rBgzFpJ^e#(hQ4(D?&f!ddVyI*N(6RBj6!"
    b"hD9N>*fZ;pfpFAS8M1JfMa{<8yck0E2)cVE-1sv)v`lj=hec@vVBc~vx=(*^MUf8JgNp5Hz*bV-uPj(~Ej8SeDAc1&%pM<f48CJ)"
    b"$G$r^{tFu&ykgk2*HQNxY9+&1YV?L89jYvrkHLcfmW|%L`7Psp_LAhcW;&Z830d0gxx8er*b5f8Q?cV?HtNH7I%{WNqB7}3&K!#~"
    b"&&e^M4fC!fJPW3&uef)n&J@zl$&VB{RhZq&;ABAhA`N7WSN*4Lhxxh=lTr?CE*2XrP4H^K_(I*oNs$vRA~#H*Pwbbmm-~#T>}CQu"
    b"QTrOY*GiGFH-O*l@&8T=LB72nI-!<Jsbv;PffWx<5JT3FY_2y0CLaqJ$|{_~$d*t|!Dh}3ctV$NVs$T};KD(xEkn>HH9^a1F@#ye"
    b"ogLHO{xFAd47gr^$wC9wL(4Gjs_*2^kbI85;VSbGOQ>*?1Gf!qZ&u;x%}=~PT**hjMiz17UgO=KtGB`*FjUJ;04Tr=SQG-1h=qKV"
    b"QE9_PBFE_G1NH*qROj~^$~w*X(^Ye5*J=o+36d~f#36ej&RlgN;=Htw34jzu4Qq3>)`sa9m=3V~XV#4GbSd#Fl(8cJ(ylEI#o&E>"
    b"fj~QR9R1`mTk_nPNL1KoNJLMZZViWcTLJiL2E~v6t|IQ8djUww#}k5{A*OT_1c)SnD+iZWacEVZ9j{MEqhkUcB3z#iks1sS7ZD39"
    b"A8i0$mB%W(AM?^KkN(E{eQ$q46reU=DxE&SIr$lLVBrGsg^Fs#hPthCI5`w73!0}u2}o*Kech_}j7Olo0iv%@xDx=CXaAK$A+aSc"
    b"@vG}Qar^5Pe{u(guq7)xy=I=pymPgf2>2Zl#?k;N3c;P2v@9+?R12*vwNGbOZ?^s3UppAE1lWKg!LX1fy!$`EL3hlB@c=~Ix!IHn"
    b"TCahaLjZ8W49(JbEU0^wqV+0qIEKO>VG6<Vk%9jqYyt#|eVkbH`L;Rte`K~Ee|_;H2YK0A={$qoSCebJKmjfx&ZpDKow)pPi<bow"
    b"T7KDo`aTha<eje%07s+}>^J`T1T~Iv2xg(N)Oy@9#Psg+`q#Vf6akKkZoEvwdo$jK$W2`$_n2|gUqHqc)qO*%rZqk%UoL<G4(#q{"
    b"=#mUvsKo4Z^3-*Qssk9_Nrcy--dt9RASfUstH&|VWR3xR<WiH0NZBLj6}Z3a7R}9rGCTPT(@_iZyBjHsDr;ir5+G0TgT_&5gY(jE"
    b">BRVO0Kb4-EKks#AORq@rs_u-WvbFLA)OguefGcqx}d=pjBmsA>f;%nHVjXFZaTma`ndxPv-}9LKQd^Br+d{jVP>dNSb<9`Lz7j`"
    b"sy+k{5Y#~X;7T7F6v_hXJ)pb_h#_3aq)*i_D^rQ7At0lH<o<5yuXBuN?6&WaAqTK}eLpCEFOjbwyBvI{fKa{N@&)az;lgx=2bm9u"
    b"9l)LwadJZcI>+4=P!)d=P*sr`H?@WN+|}@%eO5!)<Wle!7;y?zd}o{}g)j2+T@75YR!E@^%If4ZH!*iTM3Mwf@{n*EpcU6#Bv5LD"
    b"W(zbVAPU2{(Szo`nP+$et#Jre(4YgF6k?8$J2)P4Xe;J8G7jx-W+B=W;dBEcH~6+RQ%Kom>TM6Xz(~*~HUh+p2RON(;Pa=Q*ls%+"
    b"R|um4DnXymJCwE8z6PZ~LG~K3j~AB%c0Iksx)=d|hkM+UI`+C}<lhiLcJsK<CHVpGrQojJ_w}2`eVepWN$d()<7)%JEKH)FU|-vl"
    b"<(42Fxl2vhLf9>u?T+Dl`0geNiUhn6L|TB}0XaNqz}UX+c#i2#gZm9-4+zE$ha@))yFz{aq-Ah&DxqX%S2uSA9*o&$66}EBUs;Hh"
    b"B#*xE-Lz7*N41LEZyfc4d*`4Hl?UvG8?Us_4My2ES8y)3x4r_?raExjdqjCHT)Wq1v;W#aHo%6pk`HdJBiYS#g><8y5(kF;k0cJn"
    b"6enBI)B$J!6$xUtE--RJ{ywJao669Xnz9wm!;}S3A}vguHp+p+5>%n5Q4xg&fT}GYt@F?u;Bn!gnSxG)g=-l>EoFWeOGEqTf3%WG"
    b"vYnM=e2=v`4KuaGHg>#6XlH|asU263v@LL7;}_4f)j?J44>m}LlRT+q(-;`L;kxLa<RRC%sP7k8f>BEd6iVI#w+ULu%;?vEfdFD*"
    b"!n8>0rl)gEmkfhygGxbP0k(`*J|v0fPEy1#v@(OPV@XxrR^p#MBW^_9_c4Qca7(AB0D~Kd5MlEKsuR|kEi6#EV%-5cS8RH~8)#BE"
    b"`d58Oe8FS<-T8-);`&y6xVpIhbn|g?H$jx>E*jkm_R<dLqw+D5g=N9@bfR^x2kbKf2|vCqGmHZN?O$@^N9}&49?}|Nd*Io4cy$hm"
    b"%XA2AsDQ*BxBKeYgaUgBTIL?-cl;Qk$DjX>Ac12{K=-P{0!8?cSe99YP>r5>Fhx@Kc5g~GXu_wRIx7<*h6#kbM7#y2yy|p^_^d_;"
    b">b1|-07T(=j$3+kNS7rfpfEzCyIV)sZ0U>w+s^~2H-Avss}Xn3wUeQ$b9}pHZ0~Q}YF7EwoMe$(Ia9W>LZfl@Na89eB>_qiahVn-"
    b"aO?-vVPtkZ!sk-{Tek0QfJETK>;|hB_Qd<kc%cEo9h6bC!p)5>+dfF|WvA`Ovy(bCw{9=bk_}dc=WmN*Y}D)Z6#l@1FkJ|;n}C#}"
    b"G9kEsQNv&2v`fS^9-ixaXr(fHLn}cn4ft?@V#h+nc_c)?wR0H8P^$fwfLEO^7}9PEIra~8`1{?NYkqNvPgf>S))MjgN+!ja->58u"
    b"qD4<rYkZS(4-;T*en6Z<p+79_U7p~ZH$4z6a`<oe_e=NgbVzpnp!mb$ujE7ZG>5KEO$Te(9gul+)HuNrIswQI$&JPk9k~Wa*QMl@"
    b"pj+ocri?K0Q37d&uxAC6?$_MIf+@Eh`P|0w=P&Td@yMSYj|+8O+Hf7}alj{+?<Z5t=bz56KD?Vu@2d9x8SYp!d54!f!FA!4t?~f7"
    b"`*b<=mGENv`LNDVbib47=bOKtoQ&A*`?t(jzHRRAXEzc<e^8JK>W~f`5n%?5%<3!PhPtr&xo04jXHH4HG6`*^bAZGAQR1(}+c)7~"
    b"dI5<^Hr)WcPA8Ab2GujWlL^NEKTt~p1QY-O00;m803iVH&blGz8UO%%O#lEI0001VWpi|MFK=^mV=*!^FLHHmUt@1`X>BfWd97UQ"
    b"cH2gh{;#L#LCz$gMN%XsOSUG=Sx1%~?aGo@lAW2OXmLQGNx}jFE-t!^R`0SuH_wq5+pns-fd(&<eKI_WMKrprtE=nY)pQ)^tV~2+"
    b"q`|c~JwHDX{qA5Ojz;oM_(>>kqEM#d?BZAy=|mP&nTaw9@o$<)@mXe3>=$V!@?a{%GL~7_ah#2fXf{u?LipKa?q|8&7-#8B1Zf=0"
    b"por2W7rMhiS|)|eO#dLiF<+;CK8>T18X2Kak*0AqZjz<td~|O*f63Ftd{1*VX6_dRz>N5aN7E&f)weR4S5PpaysI9{(L757ndeo@"
    b"ef71Fv-voR^}32^Ce1XnG)apziGmIF4ik70Xz7j8wD16NRCPT&J-uiH7eDj}RxS%erWuGPF~ZM6(>atu8cNRx`EI0ln`WUNn#r-u"
    b"WD-a(juMSf9{5?|&7!QD>*qIT=WX%J;nDkFFz3gkzaJiZAJOvb(c6n(+9FTO3=lFur_I>-<?!rK44GuE$H;kJtDDI@jc=se>JoZM"
    b"v2p(C=Z|Nn2Z!h9-n-*B@6R!$rds#l?C{OSp?7lX{d#or_ViZ~jj=b~#0Rm4L*XQaBV?RQ(c1uJyR=>1D9N$WZVwn0nM-Ksxx|)m"
    b"m=nDS{4&Y>LSpGf?6g`notcOGU|zlGc_x{V=!aqRvdG)w1{^z%)ZmSc^8@ea<I|skxHArYe{XL$40d~?-EA3+#=E`ky>b8L?qF|w"
    b"dnXL`#^b$LySvWD>G|7g)Nb$PtG&HFbl%+wcKR=0ZwI}-oqjkN$w46fomc)~&mX*g?QFa|J-Mic^~2EL9_;k@#yhWeU+=yizw%$b"
    b"9);mxcemf$3CF-=cYALybT-Zo&p#bsc<+u5kKYo3T_+<>@y4<UrcPTp!MyZ>`vCkyPl`sFoJ6#f-fafS;TIqh2$zH)l3$d$N4$d<"
    b"8)EU}5F2@;ay)K~*Ng{x`VivSn@4xpJbF_#Ws{LdQo9oB!u%^x8c^Hx20Nv{q-9Zm8?1y1#_@t8i>Y4>=B1w4XKx<F*WMgkorc~#"
    b"uih3nb1(D@f8p&4z|=GMXLFF1da`UW8E*QkXwYa*(&V2qORLu_z~7>$Cu4t}gA+lG*2cz0D96m5tWP~Cff>}V+uG;hGpuxg?S}x#"
    b"<R${;x=_Zhb8>h}I@|kj{*Uv4M;ZmNXut|#BW=!b_A87sC?zB4{Hj&G!m4Au;vNvbGS9X~QL;tNU3n*+s$+$--8;yN-5nlKy{<<9"
    b"Hz-M-p&R9_U)+`e0BWuJ*RS>)6wLexO5+{goTSA&*pKiq%hJppJ0A&UfcbQAcCou-8K)>0vnbD_WTI`?10nk8)T_;8QD%v_B(+0$"
    b"wb~XUK6oI_qdT{C#RGyg8Ap>cli`XT`FwbGbo}Px^o+%^TD+RdOjAR+B5E-G>$a9f71oe!n7a8qjtaY*#WbwaMsYfFNsqRLyqm+)"
    b"qK~2-F+Ff)9m`f@bPu_9D^}6Qwwq7=J_t#G#6v6-mj<>Tf9p9|BpD!Jw8_v~-Ko3_qlwH5wEbmR&1f+fZ`5Z$E~VL_Pl@TK9S&u9"
    b"!~<hS-1^w06iua<X|(wmTEkW2+AxcG5hXtP6nd!{3}qJPSZ$LoW<;fjTZ*70*@hC6_<la6p_gi-$KV}5454vhIjEzE5+RdvCdmM~"
    b"daBF)PXEecQcY|oahHq}DCN@V%l`gVR~d5G@$(>x$b4B+p?dB2uZW-{XWt=iuC{?1``gq+kC#2}^{RT_=I7p$wjusc3Pwb4J9qEz"
    b"Z(o5!N72M#$a<aBJuhc^#=nZe%iWdoXKkx<l-&4n6bkZ6IvNgkn4L)&OF=tk$(o{a*PqX!{1q}gL_*>yw^i{Zty^_v{D27IW@t|R"
    b"OF+mJ_kmbF_36KR=RCoKHVZZor1>VrRO4y!RhNyRSI9d^_iu^Q{gOsCW}AZAAaEoeP%uNYv4(5GgmXB}ehlA@{33T$f|=N2w`=C2"
    b"jqzmSkEk`B6Mtc9C?UdJZ-7>teevVa?oW^XmqeRt9QOmOx(;ihU!B%d6fxWP27fTN$owRS@z<0{$7A>#<ayY0elI%KW2-xg3QrLb"
    b"`_U179-2r0l%jzv_Y279uXPXiG6?tEV$c>lYz_3xe^ouuU?YG%cU_R;M}Et5w&+O>dPWK5;2b!JvRX4i77B7MdUp@jO#63_!Y`;%"
    b"Z`OYA)t%8&*vl??{~7)bu1Rz7#wwHT=hs9wM$&yHUMNg!@{ozHc8rYluNLDHWM(|q2<E0<Tbtpuh0DAle)>rPS1$qnd!Bj8wDoMY"
    b"N=(RxU=8#NN`<=yuemxZ;HYkUK@1&Ud7I4Il@``*wEvhZm`3yb(mA@Ian4n@dan#>p?nR~$d;6%fZpB9*IFa^H_>vJK6eRp7gDU~"
    b"bArg!5SSsu{1bmsdre^7+2tM};x4UuyBhO70QY;!{L(;rK_~zgKk^G|ppIjkwhxXX3k-FUrLnWm0NF{5*!yHH?7hSbv^2d#hkZs+"
    b"bS{gC_yV0Cdiw(F?C+CgZ10PmM_xPO-+I*h0S_9i>fJ_3nBKY}0>1!G$9)?yd*R1<Q-P?q{Y3_;$aWhQQ&9t{Loc6&rHdflX?4N6"
    b"iJQn<GFd|hHpI^<Xp{b|hOEK|qB1Oyo29px4oM3+-B&HPu4p5<2gvT*C@9Xrl2GXiPHV}O@e&wJB{<F%iw@7ET-@H>V9@IYq!z1L"
    b"HJ3ZEczta2kE+vlP)`90W~Ak2{++APCg)=8mvJ%dk(wVs2sm2CUlm8=iwUHax+~H-tyR(Y(vHlolzw_4w)YTJHe5lTxXpvv7gUJ+"
    b"sGwEsXZAUol`**<@W6wzQ08Kc*k;Q9Vq2&PUO%v<v6w+2(-t$Z4*4@T#<F}T&QIS96^4nC#3oO2u!$(9Qo!>qI&a<{2#};eAHsm("
    b"Doz5$@gLY?q5+Y8POyI^=Xszu7|6xvk9)n|pex>d?u#-9Phi3U?L56zu3(q}p{!f!Rjo4gP+MnQvS#S-VC(U>Hz2ajSe%C(idA_9"
    b"h0?{5I6po-AM|z)#049VKIG{$=e2$Y$J|CC82&(stKjfj*<FPTg@TxRL6faOtI=EGxIJbZ)f=*_zD|D)P3Frr?rsiFvy~UKp53rQ"
    b"EHyijlY$*ELh0N#{E@O4cU~#^M5kIf6$`QLfg9*kI)U9T>_St^In-3W>(2eayeJcT2<ym>9jT$Hxl^Za@=N%%Kse1q_TRfRIjcwM"
    b"j8QXv^pV%X0a*>Mr4mCm$LofQD*9P*dP}qV3O%y?p<$NvwAwX+AY#sDBGWX_1J5jB_`nOPW5Y*im#>+L9LeEDR!Tw@TQsy6ef05="
    b"o71vb*)Fqeh+X`ui2^85LLbzc<io{eU9I|x?7r#YlVUc}j=@0Tw7)d(%+Ic6))p`Pj75aT=}2{1f0LYYf0k60+H#g*(x(!L5N5&s"
    b"XEb*knK10EKPRiwrW|vwwjDj0u&q^=LlF0Cmx_>F?jz$Se#b|j50yzVGO_GMH0Z5-`b^GJ*mv@-?%AN&c&;9(ay?8v60kIm8&QG{"
    b"u}#ZZ4aVB4NJlO3b{{nKM}#R~Gj0s+K3%bQi`02{_U6Mkk%!f6TTEp%nSvZClzr^q>nz#V5sJw(&it8ln~HFr$(u;tcIWe%(`sZm"
    b"+E35>^^|ma|6&4u_;7T(hWRZu{4`A~qR6{o>L(MqVqW?zhMPJzX^{MKfBS0n=*4&xBY6NN5Xi;ihn+Qpm$ZxhfukFfkbGs7OlYqN"
    b"k5_^RMdZ8?ZXNoy#TiU4{7-&jgNRP+kuw%}>>Pajq;L@r{O7T40>_66na9Nt5uQ81KRW9-uF^+pCY4H9y&C#7*$hEOzHYneGlCRc"
    b"ui25>5xIndSic1Lt(!v~tuB7Th=PKQ9bWD8RAE~mV%Ou?5t01=tmrUM9T0Zye3LF?et8rRW^xFM`T7$O9lX+>-=9}@`5K9PCaI|$"
    b"GD=?XK?Ha}8AKSTIk^b+RO1M4bG#rMO>4VykDuoP?Z*$RuD3p{F)==Q75!c#!K&<RTMue0rf(~&n{$rDwfUusjhI2LwoE2q=3h%M"
    b"9eu(2b5||8N&)Z$@TT1iS{tD$*6U^?r<@}SmI84O*g^c@UjEk)zh%EASDU|e)7B60T{Rdp1)Yb|5hVF?v8&A)dX2uYF>H%3=?Iu("
    b"wG-l8lk$cUU?*l+pUHCeda%>e`I&2adFjv>N|SXC9ENK7bksVgcc01k>kkHq>aoY&*|l?}ql^ELaxUJVd=ei3=7*f53;r=&sF`2r"
    b"xLo)_hVf#GPzo3aK73OZTgc=FC_KD)QJ*4Uvf~5q&G9ipf9Jq?tbKpd7tc8OhExqlpJ=GkrmU$K(z(_UEoZLfc*Y2A2EmLesYb6o"
    b"##M(DoE+tjt(6MRp3X?09SHCix&u(*{U5(4fBde~V_`|I{2%`ZVjgU63Pct4@lN9yhnJ~&#ES0g6=h{o^H4CA!FBD7lYCeRRvx!C"
    b"{QTnW>8Fde{<o1bFj@Oq2Yh+m+gSHea)XG;r^EXYfilTfk@Kqm_+LXld(HFMPnw|<E%EXNu{H5;C(Q0UXkr%cFndxSWKEFqOklB="
    b"AjHZ;{NJufK$(<YyOzU_Er+e=Ci>doMXMfmW-LuaMA2H5IhLQ5MhbMMKqvP|Kh@wyWfYSmUX$;OV-!q9J^recR42brf}v7nS|wO~"
    b"$k6OS3!^=gX|g4ukWh^c+YsebK3;61XEO@i5{94zg!selZSkR<CPM2`Gf#_ycS9)^x-X1fbxPe^8byw%#kMLVQL82BcGg0?&P9Mr"
    b"p*<7l8^x~TvghL8XV{0Z)SwsCA>-c7rMz~n?P@LbS>e*&PJzB4RkGS~ShC6-=B;*8R2mT7pYWX753$Q_sQ4iKsGgK-Vr=>X8`>YT"
    b"b2<m4R=&WA_D6Ai)sv48R`>i)P$E~P37mV{*jU2e^Fga76WL0NZt^0EV@?y(**xU}iJP9LiAhear%i>Z`f|Ci{&q8RLfjD>B^amv"
    b")mjJ^7gQA5<P*utH(50-k+)>d*)~!Vg}>0T)+#Sad~bw{j)aWJKgHN|LX05@cwvCYxjspzNm^FPz~egd0lO!H9X)?nd1sW_UmsiW"
    b"37$S&psWSxV#dQ|vQ^Mp5OmH$P{fZ4%zDh|^NikmU{H@+4-BeSdu=_(3(@cO#MYLYYCTfx-Tps~2oP95Zv*lU%*&fBm_|4LL<)Gw"
    b"fBYUQ4kULVj%1RriESDp@_gdpsR;3jn0;kbF@x9F>-Jx^#nWbgjo|2D-BM>43h?3G9F9=99ve>m*X}){Kr{2x8@Z%En-d!A1V64N"
    b"xWKT=!<)~_08XRS)bUSiEYtToV$G{!9-dxDJmp-ShiOHwgPs?4#4}{OT%GZm=G9zK@mZh38aUX|I0_UCODdWC<98}#tN2Zo&E!-7"
    b"Y$|h#*e<TYV}+sW@Zb48<!<JsF1qAn+q%egp|`4MLLbvi`MhYpl?R@BRe$q}bl%NxR7QpJ@Va_vX)L{)$b`}wY1VvNgu$me<nwJ="
    b"5IMTx9?cpeg+^QGve8zBh(1hi_O9Wzg{c`e)g?h}h)lIB+F)I7_xF2OLLIYusz#FzjN6XcS~FKy)lgV)RCUm|7QW~#mIX&|@^|7t"
    b"OZYudC6tewV-pc%M6l#h5EXFz5S;jV9!(NJgMstoTmL>6|K`4Eb*;L)M9L5&#f_gud>Uj3rfX_cj<#A9Wp`kA?PaxV>SS{A1ckI>"
    b"X%vZB8(LQpQ%zzp^)nAbO%+E@yJCRm@swdtlbc^ro5?*WI3P#8$XwEbP~Wi5eD<sAT&QxTZz>enAEg7g&gr)3%zWtiA(a{3KvBN^"
    b"eC%BueK_<EPERfl|9;`<op^t6U`iVMyCT3w$Qd>Pf6GMIWK%g^xW7+nCiqd+2`ra>k!2e6x*FI8d@L&FXVs#PViOs0SwHs^V>r%b"
    b"M$M@eV^d-ynknEJHiUdRb5u*3%B;)1bUFv@V>@IZAJl>$MF;o|CrP=v+20eLagui8B6Y4-BokKYNDe;MK^_Cr&@Taw;<DqnrjKL2"
    b"xoT`?SKd+GG2z+?0u|0tNo$+8h5l?p2V;qw?+;H7&yEhfvo{}BMM(HyC_>9g30qAA`>%Sv&Y;)dV<^=VCfvMP4*@!<gAFNThS5kh"
    b"DeOLkQHF1B&8ed=PRmYItpROEufKxoV+c#U29X!mR<470<iHPhNy8HsR9KItWquPE(+{toMe&8p#jjNVX~SUmnHsq|q%tLc0?6`Z"
    b"02g0PaMWsRL-Z`dq`mC5@+}3UJfJty?7qtdGS2~8eZ2uVZN>AMH!I^p+5bNSt$A5u%a04nS7iQ-3))BJ*c-{Ie-owIH_Srdr(x_t"
    b"3&h?uoJCv3EX+MRfJ#=NYg5S1p?=$h&9T9J-WaUqn}VaEXb8zFr)aSdOeqCjj|ypH0G5yar?Rhlim%PFn$+djq*+bhug|pF@BigF"
    b"(MIy~Dd+oZa(m5C>|2ijlx2d0p3&)|ikaQTBtEJ9wParCT;Hl7k6J-qbwOeM<%HTRQv3;A!!m&7PEzaG$S=f$g1%4)uNrl9z?Yo@"
    b"iIymBmV!mu>=ruUiL$So+%uJ)baHIR4kK{&l)QDi6h}<qk@BQ!JeO{kkVx?*ye(4;lSO%O<MFWW{QlNBVbIqkhSYrN#3@|=ik9=z"
    b"xpEDb6;09Hjb<>RP*~$s-J_^$n>@-RJzc_lAjQu|C-7rMJxrX)lpS64g^3QRTvG-jmV&A&$_!xUP?B9kXRiHe3y*v``#PLkQLI&;"
    b"#h43#-3v)~&9F6Z4Z&SlnsIbDblA#t9NvpzwI5nXt3)XV*URFnCUYByUbTqgW1ok4{I&}=aGC=et~3#niq!axbu3cXH7&t6Yn_bp"
    b"CUk31V-D4BpSi3&L0l+zTVJ`@ELwanvAb5MsFgog@5ta)fhLEgTx0~fdr(<3x}?czcSA_NwV6X<Nk|<2;a*^ca_)sGA1<OttV=!>"
    b"<5oA<dM&PwS$;R*m!_<_?@_rh&$<N5y5H8LgyCQb;_|&Z?nuSUz2&<g>az%A<&D1;*sr-mDAs1S76CkYO|BwIl6vH&P&83hb;5O}"
    b"HdSv_7csA)(jq#m20gWC=j2qJ|KsGq(cUMsLL7u$eOc(TuN{v3el|+uD#Ovdi`y(wVjrp5K~+*K?K2tCdimzf(oJ8N{?VoQFCyjE"
    b"Ms2=s)4Y%bH7E0Cij8aesF`|dbh}(OlbgFXQ1pD~33fH6Dj7ne&jURggx4)Kr+$wHYS&k=U7)V-#f?BahQuB1A*#ey0n16_tA?M3"
    b";*~i^KL!CQzQiD?jwq(@qu39wRm95?8&w;rs${C-%IO7F-=>L9EM)LZDEs2`y#oj-j58y3*`cH~U4m}yU$uy%=(}<>bW+4qC{^{_"
    b"%fkHAPoh5{{@UrieyOqzK3{YiR);%usz?l^3VKWxEwyOPLSHTQL62^=U5hneM2kuSV2Yt66S@*s4X~64*WqD}dW(6D3rnLe4HEH<"
    b"OO`c;sLdN)P340sn+}T?Rx6?BG)>icq3B)LyOZ-}z`hWD51NVoXCK$J*Ol%JRq_Syp?Ij)>JTNIeXYzL<3o7))E~UurCSyaC*sn9"
    b"KW|=M*#lUmLzr2gW1QNV+VD8Esl|G@7EG#Zx*_^$2SI0>j7r<LoUIys!?~!Zv94gE!C2YGElX48{uf&zR)n*r!0I&O3yP~<)r_YZ"
    b"BKN33H)FRQW?D381Ma9TMT7cc!MDowY%@<?tw((?8t6wD&y31<UJTFLBuArWMRd{M2wD4H3tb!8fA*@21y$cts&2z`^Z*cRZZBzi"
    b"*$@_#w${m7#?-}d=vIKVMQ{Chx*<;*5CbkR$If>TtRDA!yMKRlw3579t2VFJ!{yRej|Z`2gHt`0bWCJRyiFUre4y4t=r3rVnolIj"
    b"NsvN^@^V>RRRe~x@Y{T$%5Xg{(akknRj`|{Dr(i$dTSwg<ZDyKy#Zy4cfSQB?>c-q1n*Q*MafV8ag$B;(<XltnnCH3ikL@9{x<-d"
    b"(cz9@4#BhWS<K1uNMe&DWze_ujW%mO{@D(XuT&EGFy}k)rQ}~q$cZS*YN!#)?QD7qDmtZ~G;vz?<x^_uhUIJyADs0gRo{k)C5D4l"
    b"_fU0W!VV(UusVpej+Xvh<XA^Hvuk{J^{o$`MS!BApJuooG9kV(iqf%WhpEy*5ZQ57#7=coVG=+~hi7%zW37=-1gN{ZKw||p+5r6v"
    b"L+$#;>%FP)Tz5oARn^vZKU~9<uwu9dR8|O#pQ*+qpx0~`)@kNPi&rS_D)XtjDq*t+7yKy5mx@`hlsFB*GI-^Alqc~#_D4K#=0nYR"
    b"x`ds7<|k8?;rzY(CY!)7O^T2F25v3FsAx{;3_W;1f#<cXkzGFwJzo!T9kXrV=;D4ZhaY`a!ynIw&fy(arOvQ!__vBUV@1?trh=g("
    b"Pm5(dFGnh`ZjQ`XPG+`p)nupRaTG+*1w2*9FGJ2WU@QLp=-?@!6<4f+dLnNv9%LUqo#ZNBqSBKm(d~4q-+N)eT*0s49&nNRs0`t>"
    b"b;VnCe^G4jsH^eBIDFBoEy^U0W)abeFLymT8#`W<7fd5yHgqdjR2g{sW4w`8eQA<kJqed*ZVSbtL)d!gRB&xcjcPeZ+DK__QC$_B"
    b"lynyna7sRW6c^V*`2$Z+c$0UOJT@q2)|K)73BKZKEu+6aBQcYOf8%FEhi`$NS6F{OH&@p)8LP8BL@mFZQ*w{jaG&5$5e1dS(P--{"
    b"R2qB!L-<?2(?L&NwfhaDX9C>5@~r9ZtKF4;Awa#M|1CwMW|At2X820X%A9N*{wr?bBhy#{N|W^UuPpQ`N*DZt89bX2+WMEG)XkEv"
    b"5wN8fwcV)RG?q#%VkO9^4uhIJwe{*(o?^dDf@xiqsIr6S_s{~fL%6uE>fl0?x5W!axZR)*q_3x2l-}mAb=J=WItyUQey#zxy<=$o"
    b"G~E9OP)h>@6aWAK2mk;8ApkN3rzrRb003nX001Na004Alb98erZ*y~FF)}hQa&>NBX<}t~Ut(`>bYF0CZ(?OGaCx0r>vQ5b693L$"
    b"q0@aBdj}kwJb>)+A)AmH_BJ6Kn3=lE<y^8XgEoGxC6lnJ`QNWwegH{krs}8)*ix(C{p(gJrRQ0avqBKP5+sWv$t8=)G!ReZcJUiw"
    b"X=rw?MK+ty&xuU6DDpzUH({DYvQV0Qm|so_<6J1^P)a);ndDia2`iSsT8U0nWC_WcUd1vX_2vz{HiVgKo(j=Em1(|dUeqcUPwh(?"
    b"<VA+kniVaQJd&~KbUsdQCuD4xTfUELzHd8)P+7bdmhGUasqWm)W(y!g>Uv4tdH0?9?9=V}#6O>1T}>BrAb9Q&_)v$Q5-NtS8@Z$7"
    b"P>7S!@ew;5MkmMpzzsro2rJ&PV1ehljCQL-GCz>uM*mN>QFwkZ;%>+WuIHVwL*}`B0N+P^<N+5k^cW8hBR*oIx6Yd<WWuAPqdpG?"
    b"gK#t&4&87l+<p`e#84a`4F+s99F2mZ7aqUKq>zfQdttCdPF{otuoLg(kaOk^N5_Xz|775KQ2?w0Z*=0Z!O<bA^R?6Igd&3Au+aEa"
    b"32l|R(y)-&r$!QoXDzeTk7Bk|;JR&;ob%hs*<#{f&-^db>x<bJA|nX7ld?pR@tDw5QzBv|h-+9ySz(f;OT<$yxE7($vm}ukvXAVC"
    b"$dM3wWz{-VhvN`(b4(ij$bn(j64b2r6yz(xAN;J;d8w^Cx|EuB3GJQ3H!!g(o;EBMV%;+-jr$)bXBYIo+j9QlM~f#tUKFM1w(c_C"
    b"8t*&Lc0j1iExY9$$|%~`7^>sDisA{g)l0J;i0y3`{w$@?t^Q`|$5t2*jV~EQ=?BWUj3CIhum3iF6-fv&Y6O+3%Od4jC{Fh@D42wN"
    b"_{`!`Oo}1{)99zPVN$`9%F2QZu$yUtSoB<3|CLrMV8-vK!G1+{nuq|AWr&diw^xsj<}pRsfP6=iIuvS?0v0NXd~w-Pc`UU>S=g2Z"
    b"Q8Mw@qL6X61mAl0oqJ!MHQM6ILO793Ll(zYLI1mR*8GzH%-@swzvhd{mH&BiJN<3;f!v%eJ`xKyY>acGL>D<-RhogXW06|55S#pi"
    b"9J%P@df~3;-D4Cg`w+vIg^8J?)^zLmS5ANB^WV`=TQ?YmLG#+>e<#0}tk9(*HQ*{JJ^sL!@W4u)B_NZ7-5ZB|Mi(&+DyBk&iiCp4"
    b"tkOx<yaEA0Ah2D;A_0Upn<UA?61)XX2}0h$|4Jmzu9qDJ%hrR~jANDrAtMMirzFj^d2&P=sz(Veg8KQx5}jZ-7A&CIg(4`IBw-4="
    b"9B2+otVA3F`Y^8LS|AMR6_^jj7zl@aQdReqA#|XMivoRRDq<wfW5%(y8k#kT2BR;|FQ=C?(_PW8?-a=%Q?e8(xP=qWpxnsq*_HDm"
    b"b?&gpO^d@^1#!Mn6%r@Pj1`y&Evyzg_906Pc7Xf-x{o9;>)hZjvaL%1Pum894Ij|I7GI@tRj;PFy3J1A9e6cJw2h&Q(?RkGOI-rh"
    b"P-FDoNmC7P^ptJGuEG+Cl&_E&X9C1NA0gdBwM{1nZ|E$G)j=w<OeyZ0PUo9rPQH0;!prj#xR~WT8fPFGsl9&RhaGxvH44|%h<SMi"
    b"<pPI*zz8lOu(1Vw-gjNMODy*Ze&N+S>Dp~AZcpA(#HUixs{Vd~PWaE8+4Oqxs_br&bJC*S%|@>v-9@^DJc0mac@9Nb*92yg8M?ND"
    b"PRa9*)OSIg@dtog@TSVrclQk{7A*0V{7Y=zaQOx8hh+2T(|=EB73Q|;fo!9Nve5jXgucU)yVHiry-nV~*ndbNk#{K!JFK;KNOKkf"
    b"%a#?J3t51atk_sEQAYA<OzZgd5T|;eR}WH}L9r*f$ss4p0p;iuz@WgUA=BlUmOAPUD>~@lTem6>cw*AVOoPB<+nb<ODcosjAc4%1"
    b"6UdbAQ#p?X3>p5unP$h{n<=oCp+bK$qiWq5V8{{aS{4AbOGs~O0R3z+yT!J<ZXgh{({y3Zt8OfwMD-AqG7jmRt(m@ul7q~6|6y_s"
    b"OwTcZ-=OUMf!z9r<rkO+BBohf34pBXRe*}`FPp=+`1P(rS=1B9jsvsc4{8jVQb>y(NZA4r?7zkGry33_mMy-aIzg6czrtCb=hVL6"
    b"hIfA$szcDNCzWc-QaXf`7{i}=7DX}MIW}Kh%swr;1j`P|yrFCF6lLOvWs>hFNdU|HIr4HQd+n5i&#xS7*W;SWqUyPkXMcMX`~NLF"
    b"+%XJ#SP3`0acf~U=2ZE;H@(%AJJZ|#jD`ao<Z!ygyqBhDNI*o^C4r5NL!@OQz+z$j1=DQBZ9CK3rdcs$AKdTpePi}(@1qB#2F70?"
    b";YlJ@f}RHO!||t8$o^Wv($Dn;74EgrUKDw5Deg{(Ehge8heeIBdp4iHaSd+7f*@5U-$uKyV7Jt86yCy0N23TaYW_@Kw%>?8BQF><"
    b"a`m+_O{S0#B{#DW(b?`L+hCDHyJqsj=-beI!HvF;-P-p}-}n85$<+7j7Gv%!cq3}A<IY*JEODZ`F*{Z$AYo;W^2WX&W*n}}J0~3+"
    b"QCWS&qD_wmCG;j2;~R5Rg8?ZYQ}Zu^wdeHv&2)~am<qKW+RLDx;OKW`G=2C@8BK7EoE|H|&(muhc7L6oe~)Q3k-y@1EgrG87?0M+"
    b";S7!@H5c=Pe46rT1|3{-w$qMz-Htrw73ZGL{{T=+0|XQR000O8001EXq)7%<Rs{e6ZVLba8vp<RbY*jNb1!dmb7L_wGB0yuVRCd|"
    b"ZE134E^v8$R&8(FI1K)tUqNWNgWWn_n!cb{GzWBDw-y+B#ZvS(Y=xlMN}|oS3`u!gumAl>*^cAldIl0pBK44__>f|ZU9C%P9JslJ"
    b"R61#LRVeFJ0-ry=8$+TqZD1mdg@u(VOg3KgukrX24&vbuE*=hGB8y}mGsb#7m3uT{W+m>C%{;NoW;hpio~cPQ{b6;{n;M-%DI5u)"
    b"7Tn>q*ZceC{rz<W*H<?mukRzcyZLhUiQkQ31c#?b5e!f8@8IN^9}oWMU0mMZJY4ZF5!9ov+ffZu&nh&;I6grLL^vD{a4<aTU5^{p"
    b"hcW+jb9+UWhNlsn_TF85rb#eZfACKP)o3uF(O}T5(WqLZccV8LG<wb2z&~NH*GuITtX`Nzaw9ArL9n!3Pp4M8@T>>;s3{cM!2r%j"
    b"u$93%cwZ|OdW=w3!h^^b^2!)(0`@S5S~*`>2UF!>rQBQ<pbH6^DkKa2b}RBSlNLX4vT;%vBQ`-L5s6bvNdm^=A6gZGnN4D+IVsxU"
    b"FakDFGZw-g1iR6Ow{IbnML=;2LzrS3;YL8ye#K*x1GPy+LWJfBL)dQ&@9&6%3c0`4YlmJER<M&y6hAw-mDCH#kqx<FL@|>=l?!1T"
    b"M4#~#2=5$5zDXtu{sx1-o$tTMCz)aNz3nX+8C$o;DmPkN^vucD8vYzXlYAZVlElHL`35w)#*c0j1b%CxvRAVtB&==v*84h`Z{SiR"
    b"$*gh`?50RSS+Ek%+#$o$g;B)}meODm5Sdqq;T}ovRvJ_)MfL*BO60oVs~4_ZIE(a`V5Acm!4#Z^)X+&%;XtddfARhja-GU7?jY4U"
    b"7|XSjMH*BG@$GPLeTKjN!^iMHwMAKyc0h3?c7*T`(B%9a4*YoO$HO`|(5;0j>eQ$)!l+KRnvBwyM4l@ngB1S~r_CmUm#o~1;`}F$"
    b"1B`+!oE_bpg^Umc%P7}BM;`>{MTcckORCp+@6}u5@D>=k!-;!knX@on89ct4gl)dDyOZz5(=I2T;i;3R&)<vT@$vV9#aOlR5P}`9"
    b"?R7KS!&a_P)p*4p8)J1xhcuo;z*a1RLavBBBZgyd1QTk+giVyfIw5SGCoK>Bw-^iuB2^z|f=VayG_2Z^K+7YBo`)|s)?4%{2$)m3"
    b"<fTQ+%<#o2y=V1%Qoj>QX^t?j;@BWiRKJceB2CMQn$!EH9(Tt32c6llGdp~Q-!Th2dE0rYKB%@nV2hxV*{0=D_*y2!)Ht_k;E*!`"
    b"t;FdfFKzI&HOW-U&VUtCYipA}omZdQd4G98vCu}%R6!aT6eK8eo|Y>Qcqxt2DTVW_jYA7<WGRK~Xmv|bCw$ClCo*1t9PQ%10o9v!"
    b"aA~<xm>Q9jM$`Y<mLa@UYb>}Z+b)q<Sv5h&S1NULly%yFYoJk^OEsIjR&Q&j;v=_nF+4s&d3|Y#tA*_W#dEn%)l6C!ggfxQa&c`^"
    b"gusB~{%=$E=4nZd`D}3V<(c_|_w%M9KJM(d337?f<W`$pWa<}IQM`?TC{oDu4DV)_<FB`u9z*~ZX*H?pFI7%cVA1w>w<Q*9T~`=Z"
    b"!9Pc6FU2Y~8WQb^OuH0axM}~C(VYbQ9_IxHpK~g!jPo3;Ip?e*t-st6VVjFyd|_sb9D(n=BuJ%Aj4GYd#fbA%C!B{nJ7bZiT+~|v"
    b"w#{zz#%)SDqRU?dbD5PRb}LtP!DuTk`ya4=e`)(wMl^7$z~o5gS|!qsc3W|TciyR3WNvg2L5>}3DX_%&oE_IT5SUtUZOXsMn60lz"
    b"yS;*z<DG`#=Q}n1Ur<W}1QY-O00;m803iV8yNxGr1^@t*6#xJu0001VWpi|MFK=^mV=*!^FLY&dbYEj{ZE#_7WnW@%VRB?HaCx;@"
    b"OLN;c5WeeIU~r-mniUmGlgW%vZhG#dX)m@00}+sfn6Ch!B~8Zvy}JNkq8^r$R<<4lu#0bZKkhC_DgA4o+l{m;AuF}Bm6nFA3Qb^)"
    b"B)r4{k`!6VHMfNhiIMK7Br9EHWLa=6h<sK;=823brK6F`%0gR`nCIr_hMP^Qmd)iiQ{*EjUUG{Qq@MT_F8zd+S-DcFY-YYn{N{T9"
    b"yV5cNAp1sHl`Ctdu_G_&p-Sd~HBkIu*v^`Lwk%SXs=PO7pUZkg$fOXG@x-cU$+m?SqtQsn6)CIKNT!Re35;6jJPk=HwJJnNwo2Fy"
    b"DywoE5-&RbG$QaqcdA^-9efha^R*1zvU(a{#&W=US1)^4Yi+0ZN~VGYZWV-}-n!o8<SO#MLDZ~{$xSQat=Vd2C98uRU@Ss{w$-?{"
    b"%5GeQqN0>}K({m`x!j_Q?kF7-ZUDBHJnPJG8a3Df!H@h!;Ma@?YwFoz8wAv<OtR8|dg{UAuT(zEl#b8JK?ESQQUne$nv|s67;^8;"
    b"xpzTTz_hPG4ihvqiSY8Cn<h5s2P5s@Wng5w>P18}L<4J%*%x%UP%h#^+^3S~RT;E`QQ}7iOLb9Tq><~rwK>n^V4<h*T~F#aLfv2l"
    b"?xpQw;BQvsu<+qskDnCjyg{eNlgT6`AK@Lx@G%*Ot!Vc;5`9L|>BPy#GyI&P?4rY{G7Ple{QY2a%n@lSQ;)!j&*42i58wohR>=XD"
    b"d5h((YJ_aCe3&(0;=V<#*PY~f>ue^>TP-{9Y*hAU3oolXZRt;F)9a;SiP`7LwM2Ri9#Bhg%aioUX>^9(o(e=JEytA*h9A@vl};r6"
    b"MCb;>vxRhxIigIKOhfT8s>pFJjy~dW2FV*Q`EyJ!K%_kRUV*FyX{H29n5Guq)V1&ia`#PF{%%aNkr}_JRppTJs!Zk<HDb<blp(g2"
    b"(iy^MNm((o;nUgNL8XxN=eL*iLY7qdn%N?iP(u>Pm}Lf{;5sVBTCxhpwB;(ddrYP{b3t3<Mz)2LQ*6D&gAXmd7U*5IgPTUn5*%W^"
    b"hvUocbmh_|Zqz1JVk0cdPjYX9%TyUKtxH~AF6!NN?L9L_7QXaTQk8PV>PS;UJpdeEbtQ+aa9>QQwXz)gfFgNn7M{V`1@1U#z#Ge#"
    b">3LtC)2Zxy9)AEAua$wK#t>o(vOiAx{^hJ5TYweD2|^9Dtap<!-${5(c)R%(MP<v%vU0d$_VRLAaNG9apb8=3jH^P}U-XLm;j*NF"
    b"$q3s$I`)N|S-G<Tjzpr$N^GN=kYNo+6<Coo{#3VcPGLw~z&+6Mr%MQ(P<WKe-;)$v92_Oe#D)GqKcvehBaO$WQ_=&i_iV_p0KU~t"
    b"Zsdo0Xd>u;1Y7PQ6$ImPw2?dD9i)YzXE3G-4~8Xe=faS{jOT)7%4FOon_-jUQFYFm4cii9ASWQNgSyM@0@Qa>cxd1Fp~*IGSGpMb"
    b"q1$oZO~J{bO0BP&*Kc(S@E^ct8F+oKK=A^fzgIkM1wgk}iJ^;!UXXh<hjF;iET;<$@*oIWeuI{bZFK>AcG-F(lP6PUE*fo>V1<SZ"
    b"lD{=79gR*^1LP82`qa`f9eeSf!C$yC(tMF?xeNZ`X(c~vji)neppUH2FM>4cX%8H}ejz|tVCMtuuirX!^0VePars{?teXypu#Gu="
    b"JIJQiHs|SI1A9o<y4}NgYe!B2c~0fXU^uqA5noFj<IPE`_V1zNqi-<TK^b$E_KjjwCpMk+_<yy}ye5JV7K)+2PHnb?TI>HN{fxAd"
    b"8XrsyPf_i};Yq3+?iDM#3-=*(C!v^xA`Zp$F`tBS2xf(|cnaThd_O{o>rQ0#bCbcYh|~<uZhqy_eusPEKJjGw;b@~FVf|x`*NaoL"
    b"?fJ^ox#TdZ_aB`Et-r#?kZZELXH1)|g<3f+p0Ng#^6`}8Fw6m;f*7fIbRR&=13`jB&GY;$-Tx~>=x`k_F*eA8NjQ1T<FLNCh6n)m"
    b"8X9!F+}<MN&h2vG@~A4|O9tqWLn7S0l?1OG?;4kPCz8}G?`|(}r+LEmOT=l&0hO*yrNLI#K$hrW)Mfou1sUHliRs2!0oYOSAqINE"
    b"|Ma>>gXbqy%pyFz<43%}2UBWA7{doVjFCI2B@B8Ql`}>?G22H|I10Dkzfem91QY-O00;m803iV6Kze;h2LJ$P761Sw0001VWpi|M"
    b"FK=^mV=*!^FLY&dbYF9HZ)0m;W@&P5cVTj6E^v9RSX*!7x)FZ&uORp&0bU(TxtyE@Tr?M_P1}<!>}>lGxP&axHXBLQA*nd-ukQ>g"
    b"*|HK}7F`4Dti+k&%<!9UhNhH``9g86g)B(Ch()0dF-uO&N)kDri$ug3d74aa$!!*cSVF=eioV2EO5l+j9Z*VpJ&~7E86tIWu4GQi"
    b"*eo+KBlYWV@Ysl`swmgZgEp#4jMFjelIuoe0)I3980TD<al#w<su0F-ZJOu*!X~}m&FJy=uVm;<2k^~se-Dg%xU<LDTx6UvKY&PO"
    b"_QpLwC}YJ7qhF#a`Grs;Wu|{AxRhEaObMO5u^BItWl*kH)c1SWlga3L0((du@ZwD<Sp*AiJo-3#!tAgxikKB*cMoIg_ii2@L7G~7"
    b"O~!(mC}{6*54Rsz{v#5|VlTlQlV_20byMkQh*Wz`%mF^$#+v(IdjviypA&q~;<q@H1v99{R#K%bE>gCPv$=an5;$K^^K4#g;%8QA"
    b"@WN*9g+75V5CCjRr{0XxJ~@m0wrH?Y!f<c!9t{SAt3EmJlfnDl==v^<&d&EsUiV3alJ|qb-F~Ux`XofDi_5JHdK)0Xlo|a|#hHgn"
    b"ipOco2j3~R9XO_j4x!q9XU^;32A!~yOeU{vQ9;7JaIbn;=jLROP$8-V2`{#4D`A#x-Ek~5*Is>IV+81ZTxEt%TW8uhv^5|7ispa1"
    b"RhxZ)>z_B+)UTraUStR~S1Nr%C)|)v%YztcIcCEzSQrFAORx@VUV$2N)i5!T`Fo-A6_o7pk^tTBWf$!>X53_Gxv2Khhth{S-IYQQ"
    b"K1e~$_BK0Y5)y&3eamyLZ4@_^Dw?W7IVN3cv81e^wotxLT&3zH&iD`uZMU373dAH}k<H`8NVR5j$ivbWHJm{PUl1chrbhAv;_gPv"
    b"-;Dy*ZGD4m$rICdhKW30a5~*6xlJHPeIkmvWG-8^DX&SOMFE?w!BfxoJIau{TG=IWM;Tu2QT|XOEmt;%4~RGJzR<WVnO?@x#U-6?"
    b"J=uMKvLWjy+WGbT?6OtSkUWUZDsPa0sX1U6RBT(S;9xTk$PVgg5DhMX#|C}hf1%pMrm~ySoAK!S@86yt9-rwEi`wu~A10ed%(E2Z"
    b"w)}0-MO-dZF&8{_m|(~f40?)4S)vlnlDH_OVf>vZ6%btqY*q&ng6WEtir2@mVijJ#gj4eGAqls>TQoyo2AUOxkskfi12iHl4I~DA"
    b"1e<*T9-T#=vvCndU#D##9W-%)P2+=&uhHf75EehFAcP3iveox-$-oFD%-SB`Hy{mqjB#P+;_r>=hT29-No8%6)hq)7z|yWcl4lvG"
    b"9Zo)8+qH|G)2@owLaqvy=R#UivHfdv%oYr52K>CsKizXbUIuQ&KnTMBek3F9Mg-|V7=4jNw(e%2-F!FY)ak!JzMYMh+)l=awu=T~"
    b"c-xE$_&K|~`hPaXL6D5EfB$UHy79s$;W>QS-n$pCZH0D9=G-L9;j^l^qk<5fzP#^(V<shj0RbekFmN5<N?VW=@tau0hPxJ&^P&QY"
    b"Jcp$Zqa`*uJoybI`kT(`w^}6*@F@1O#gJ{M$dq2lz&-ruletvZB=EU2-RfDe1l<slh>Nw!-2}E0gu#1G{Dsczs$(I8qQS6v+HMXV"
    b"-TOGxpDKqZC_m^&S!}guI7)Kc%(W~I=(!VZ)ZCa)r!ZI~sr>_|V|#{2-3@KN3heES5MVtD5Iz4A4Wdgz@>u<$=^>h{bN4a;yV$fj"
    b"+HGEj+m|PrP<$bv?<n0h(^~kEj#@X+7A$r!@XFVH0$D*6cpl9${C~n6CGmwUO+bCj(jCwqE=|@&(!Acu{m#dOt1*sqsBv9D?iWO("
    b";y=FKJ98tL;7Z;x=pTk(&4xjVcWyvH4$$$yeSa4OjTp><uioxbjrZXuCs&<>{3P)0REw>5=mz4ApQ^GCu7D31Nn!v5vZM!#{$Ybn"
    b"E|#%&_b+I5sdsw94&|w%X4gKw)a<+VKaVEQ>@VLR5D_~Uo@T+~^ZAvyDZ%#idOX;0?xGT`lq<LrxXB*i;5Zi&4uw?*oeEuM^>oz&"
    b"8BD6%IsXQKvH)kMtrQrw-i0J+1XY;=mwSg3kAlozVj8})KdEf0vvUL}ZscN-aTm=A)^S#Gs5-)dwQx`-+d1~?DCQfjUFJAe12$}z"
    b"Alv8m$FcPdP|V^WvCuGZ?V&zkTnRgO(;aT6Cs;!Sc%5Isyp>47{1Ddr$ai|34}s`>++YTQywZ<R94Lyz$-4R}nX=1@7bzh74cYjB"
    b"4~5qu?7mgEypuu4uvItM&lG6jX>v#IzLWch@$dh-9*=4hcIN=5w%i^MzS4=}ynunX#BziLx+DAOy{ku8e~_C~knjU2-BtQ{o9l?X"
    b"5#&(WoL+%jTUL;#t$r$?*JYn@MhaO_a*Z_E6LZ2~B+NNuWH=<0u^eVa#;8-<FettSh5rFiO9KQH000080000X0A&VbH_8M6074D`"
    b"0672v0CZ(@baO9uX=G(@UukZ1WoL3>bY)~;a&&AjVQh4Bd2VBJVQpV*X>Mg=b!J~;WoTh`X>W2ab9SXy{cqwn82+8V!m#NI8nlG="
    b"PFve(<0!4FaTEcaR-LNIAr7@_oYZlOIQ5U;Yv=m|4rx)VIQHYm@3&vh&d_3Z^KWlLSA++ockd7`sY{8tM0c}E@BFmi^F)tfNkrr9"
    b"3@yitW$$4+dFmpYyx@203C!3Itvnt`fhi{r8tqoh<G}R~!b}D`z7lwYHl9P+spfd00fN8j!xG(dN!Uq%-U)X+fdaY-;VkNL#HcN>"
    b"*mV)+jzV)!B8R+#oPb*Mp69xnZ4vsuCuD%+3#>?Q^$J@#L3Zf6MCjdW#W)=dQ1F5sZ`<48;8id9m=P%n!b0F(py}oWJ7-%#VRq#)"
    b"Mgx!~=&F_3WP(6N9sq3@ZHUBy#5QGA?ljr$>~4sJ7fQ<4z(};jZy{#NoQ@`c3`nZ6C+M1T%#@9Yz}CjC(H^;A6j#IEfymK|r;P>}"
    b"Gh`%h-e1}c1dos5gGi;g;|LN27G5!7*=B3{FdetLdq9G$6=pPf82xQjP~gtht3^1r8L=q$Lup|}IR7@B90RtG1B2-fqbZn<JH)Y~"
    b"IIvv2p=<|YM*)W*;HoMze`Cp=Ps~<ktqO>To2@4tu$Fnz|Km$Ho3Nva65jK{Wy%+p3Tv}<^EjMXvxoVz!VF4**YIICB%s4?5DsLS"
    b"6do(!`W2k-ZHcf#-wHY9R8k0>AH*?Rx5LSzdiIt&64C-RHwNAG%T`}?NWcv)VjQ4gT#K@Il7L$kYomjr*wn!Q>yR4X(^GrKW&b$~"
    b"*6v=UT}0Xyq>iP2H+mcO%Y-KY!i{t^NJr;;&QIiwT)7Wq=Rj5Ywt{fj8@;Q`DnLLu^{NUVYYhd5F~w2%u5zW;@20~lNH~!^`W-Jv"
    b"DOjiZTcUOhfe<XI{Z>mdP)lUB0#RicG&)xrlG`2g>umepzsxeRXFQj|#W1jJl?Yd{UXrX;iHJVIo0#dCM3ejJ`0L{>GL!g4rilg@"
    b"=+mbx^wpFxP*d6QYEGp-%xcQor;xa6N0PgWtFCNnOkCa$GS`*S(&qZ=nFm#ju^3sy`F!}4SR+yX_p0uL&xcjtuin?E*>JJgX9Bx~"
    b"IrfBten)L@w{sph3?<KAe|6Bu#{nvor#c_hQ$0@S<GcICay%d3{6sWVF6ISUAW7n&*3}z2E$9?dHtM2wvz>(X$4BZ^r9)DFQ8SD8"
    b"l4fZpr5GIrus6H()KV@SN({x@ubIF8%FsfC(M+$loTN#qYMMrQbNxluOm4DH$uR2q)diohw$W`p@*wIAp(7nmmW!w9Xg>U=8daCB"
    b"!$|&CT#nQOokco^uB%PW{uRB>jBrIw`kT>-3l)7fPx{&BtQ?uSS*VC9O3~{94pjT9>Zw{os<8wi5wwobd8$S?<Y53ZQ=aQ+w*vcM"
    b"bZAj?6lqm8&rh6)YCIa{_NOhTYKWm9K7EfxU|VQ+(O+%f1LQinI?MJ{fu?UI<*nikr2VJwF*RzYPV5}v4BcG!0_u>GUsN{aJ)+KU"
    b"rxgp%Nv`mYF5db&Egl&8CT%93ug&PfF1w&se`BBiMn!-77(JCg|Bsr6Rx`St>q0$?xob1+imnO}2*7JIGRn`&)t^~sg)Vd4&(#c3"
    b"Z}^XXgEamFP)h>@6aWAK2mk;8Apj}!nEXEq005*H001fg004Alb98erc4=f~Z(nI{bY*99VRU6=UvhM8FLHHmUvqSCV{0)oGA?j="
    b"omg#iqc{@&?q8wfu4?d(Ljb=)w)l`qJTs}yOy=Uu++D?4m5_wZ1Op2qi7%D^ek}<wPMqBB`2z-_Zgsbw?tX+}7?)Lw#EPRhWjyC_"
    b"NyPz8GJ1>dV#YHhcqtHBk~oEbIgvjQD$vDzeuC~C%XQJ^)wyLDMz0sI^Q?f$#WE*F$(!dDDOX7xHji1^i;8TGaw6m~s)xV9V>6{_"
    b"WkHfZv=3F77a8Sc*^CIj&Z9Wtz24{9<qQQ%i;1xu!?<r1yv&k2ZuTv(2t4aav+>ErmoH~mFx%jsZAZ30W}Hv_@rVq)Xfk#~J7l&8"
    b"BhHwU(6Mb|^yXI=C%@qj=NBL5Ao$or@H50+KDBKZgFmT&*jabR5i)Fd;!r+~d^emBHgq|6CsR9`L?LxY6VHhvK5=YkWDK;Hl9H5W"
    b"=^ZZwFSLs3kWa?Wc;c~e$lWOgGwIahpmM?@pYxDKgiMChMupm{B~P`qKe8tihYwwshtAlELN=i;waM7GLqaK?aN^po<22Gqobs@W"
    b"u*mY-1L{VR=eT2MI30~xWRJ%#4P9^OaO(ThQ5c3k<5T`jffgS7p3NDfB&5{!Bb$%t$OBtw1WK4av<Z#K$n#s_e2v#tB5;{#1r8n3"
    b"aWrJiwf!lbxDj=1kMhaL3rDUq<zeUzeP`&sP~bg`v9EP-5_$fFjhW}OXkvrG9%1%~*uEVxxcY25wyDzwFd+g<r1JvDDNQQIORWgP"
    b"HUb<tBcIrz>k!u?4w+1e&xf`P(G5M1PeT%dqNm=s&&Ttb#E0n&(AXXzzz$q|e}G(hH&hqj@ArB=#v=q<9!D`}xDbh1<)tV%S@(~W"
    b"NiYP8nn84k3>Y!gt0*f_O4fV;xtMb*ID_m(9fVpjBt~i0n&giWL8M($>!A{s$w3$nH{iC}ZzqOH7UGz}+&XQoazz|7GUN;NnDEq;"
    b"y82HG+psv`mO*x*_iBN@wc-yfUP2r@8sn%{`j?=!cx#$+mc%7TKS)yXSy5yKtoJC5d^*~?*r_<5Vu7?h&D*B|T4n-0)+;?3di{cn"
    b"sz_xl>xdIZa)Iv)lIOf=0wnl@kik(k1OlD%EGtVYcLl4=!T|7FtGqMnph*E!IUlFXz^FuY;MFVA6-glgZH-XqIy^+*&c1$~owiOm"
    b"E;2{1AKKBhFJbm_2DoX~<*8qzROzx-<tC;0K4wtqI`{nnveXk)=NL*}=N?wriT3}cW3Wh#T`kRxl~ijYfq*3l%%S^^*-}$GOc;Y$"
    b"cSj0nGv=;a4|!JN%q$<|#7+IMkq=PBr5%t6SqNYoyzu6K7k%A_2TVnQ%hj5cx60Pd^8tOUeRQ;sZ-hiNF?8OAIvN76WwL0=+V!V4"
    b"pP>b;vSI*;%@acT8k&_%>KaZj6B@EgqR^sQl?qc!_ho`P|24CY*I~S@vZ}0s7(?$`7DU8ZTAOi%9`#L=N1ZHDtJYSUd#v6`JUO|}"
    b"yfiD;B#Hmcv8;MfZ?giYTwum&LiFmTS!Pv1dF|$3(T`>(8e8_z1+70J+e=iXIia^u6Yk@JqmBkd$}(Q2(vH$X=h;0kYE_cCi2Dq|"
    b"lCq=#FiN>15*aFaF2!Xz{iBNSNFrko4Ozsgijvk@T1r!Qu>cju@20Y0aXmb;7dOb9pX2NElN&t0y6i8m7wo+p?#t@(Zt-~i`y#!0"
    b"zj*5Z`ZuGkJOiZmP-^2AP#h?*+chAx#=`k^k!mB*!i9N@;jhL3=~xX=l#pc^fb5s==T~RvXJ2P}3jiTnF@VC|g5m`rj9F7*6|+k="
    b"Do&-46i`wV+1zC~N<n}clA<7+ZWK!6wH=2bOV*{zXq@JiC}sNrkFreETMX`&A{LcWv|BS@vLe$^p$?-M2p2R583d!?%kD_OQ&RS_"
    b"vs%fudt~3B^AkKj{_^d7Hg9#ke9?cNs=D=>S;7VYr~AIl(;Y`%W~<(-y$$${UZRov_lguk!jMv)1NccQDRUB2Xo89kv#KBox+6tQ"
    b"!h~Dftm!BzB(wqa2!sIgVUsnm>!bwh>B>S^kRl|xC!10>S9%NM0`?lp1Hi)SRvzt6U3(x7f4cDOv0Fw__k3fAJIEmv1bYCnvs@eD"
    b"KT~H~4W`6oyD#?zY@ptl+S8`qwR;Y=V(*sKS#S*<$J9z27oLLz@dV-naOgMd?)amB4cwmbyH+WL{T1qZQzv1;X;uKitWuL^>orNi"
    b"fh1cFkcihjtC~c-kHt!kTN#`IAxDgt4l2iGF$fIkdwqo)#Z5afSI;_rraHP=KeM=9S@J|B`&=MOs&dt#jCB;Z=RIr3{!%coJkY}G"
    b"krzeKnLWQcz4(6B`WQ66T3WHBAWe8cZ^N-wU@(h|9R|Laqi+wE+UOQ)AfWv&AwwZIO5n(MF%%$c$%SeBm|dQoA75Qu%5u{R8U40m"
    b"r+}Dt{H>zhYC?5bPz;b-=VDWbxAw(a-@?_@$KNuzDk^nsh)aR9+u$Ps5bF7P0f`QJYj?pw$@M#+1I!z`D`<8qsWwz20W&+NYT1uq"
    b"Gu1-<Ewq}0x^>0n$(<CNQz%CioZOhuC!+WvXlVC=TEubP0}ZkWl8$#{A+xGJ>Fak};MBxk_EMeDZ*ckNLfy1~c1(CJ+iR56-3?ZK"
    b"v*ooS&5i}=`j>XIA-V?#lp5-vKX82$R&m1A?N51i)$Kph>>vUfnsf+s=Lcd5u*Qlkl@bRI5eKd<&$`HX-#&qx@9$n!AhP@b=xUWH"
    b"75jszZ29zkKEsl9eE9w`aP-i8_U-uc_-ckv&H+91z<G6<FMv%+WuRI%8<vGX4GFb_GXu(ndIL4`6$K|B&yPRN)vBk!ygvWy!{ym2"
    b"P%r%D_@9C6p@Y+}vkQez1!Mr#epBQ!^=`x3zihYf)!Fi_SbtQKR_myM++q7QLbClt9U9+MBBe<p<T(W>3~s)~gnUKr;;hgLc4o_B"
    b"-_BzdNz~^$i{`n}zv<M_60A_Ha&HHa#X)LQ2(w@SqUet7o!+Z;>^53mCn96Z&6Nfe5lC-_%ttK*92bZ+M~~a3-nC1;doo_uiLK%K"
    b"%&ydQIt7s=C_qx69fdrhl~D9yoAQ95!ym6eww08fHD8fZwO0MzX4g+J6LfB^j|?>(KdQeYd&r(t)SlV?GU$p6Yz>9Yi~#vc%R!aK"
    b"P?WXGC!O&uCd)Jfo<NP8x>fu3ZiL!c)Hkx0G%E+l-n(6DiJ)UV+V;Yr*)z3U`}U^Z6I+o#y{MuuF0@e?!dS8qj1^DAcunFI<C>tU"
    b"Pr<SxH=l*A<6>FK6WTZR22MLAE#h2~q5xx-QH=W?NsBOsNiAX;O$P=e#U|&0Yy$(d;z=GDCo4{Gq0gf%LTgg|QF`M;2?E`)j5oB_"
    b"+q_TdSALIJ)2kG0Ad7Oqx(d675QsO&Ake8AfnG)Z$#t4fY`T%pH$d0cvj<=Z5+U-vwPhjdv7sXU-hTj4O9KQH000080000X0B2nM"
    b"h}Z!D0Ehzs03iSX0CZ(@baO9uX=G(@UvhM8FKlpaUu|`4bYE?6WMynFb9Q}_VQbqk5Qe||SG@K1A=&IECR<6<d5o<i1d=Y01_q-P"
    b"*}f#AvLqxK6X=hh9J?gTx*3GIJKcM)9&RweYI*xJp7WffrFd45bbQ0fOfX%}<I&|XRwfqAkqHI^+>>>&l41{AWtJQ&O9iq$+>YRC"
    b"1#MJO<&G<fAFI_jl$CH?3onS;Fs;eh%SLD>9SN+b@h}-)jWEE~c=X|V7{Rej5XKWoW{j%6dM9aN$T2RlSbg;xrBC{cLYI%t47}+D"
    b"(9E!sywyXx=7rm_bQ~R{Ed6*A>GV1}Z_-?o;F8khuaY5c$a+4kd0rZ>?^d(v-S^wDm2`VeX*gdl9vAEReV5#E>C!L^`aLdn<&X=N"
    b"KSgMRUq_d5G8sOgV2&|A_q?1P%h^ja%Y})&-V@0P_7K>r^v$YrP2JG;L_xO--oIznzX?!tL#GDbpAYM(BW+#bT|54!amO8J0vT<&"
    b"3;@1C?-U&_QY3hOeg#@nI&$-Oe0%d9ed04-HPy%4jh`=iNfcJnR$43L{Bn5S@T))~Y+gmO2*5<m_7-1yTKVPNQVYHRhu?-?W6^g1"
    b"iv!3*rYiq8D_7DPCG25b#}l8@7hL}$ig<GJ$cN6VKkXU^zX4E70|XQR000O8001EXEGdEExkmv2>H!1*9RL6TbZ>8Lb1!aXZ*OyR"
    b"V_$M<b7OX2Vr6b)XfAMhcig?}b{fgDF!<k3QQz)m0}^+Tgk{s~aFc|s3j#@QTgSUr0R@x|6itDIym#+44>1oh=QZZM$vnx#C9^8)"
    b"2Dp2lS>GDEZ9`RFA|oRsBO)Urf6+1r8Es$>t@-#=Tdzi$3O;%Di*{|=H@#j%bKuR?%#5t5sXbZC)!LY9E7MtNeRDpTXvw;@8m;FW"
    b"t&pu~IgP4}tmW+4SVH+icC$%ku{GO!I+_~J1X|5%ou&C?na`RrA8IpmzIHTxe{s{h)2?ost;=3oo7*dGX+ocFb$h*9tXJ4*x7}-G"
    b"9<+tATv<?JyhgAZoqKApb$O;a>&3!euHL}_XN#%1GPSeLc`a9KHgXrutF~s&)>C6;*>mms=1yBI?I&w!4ztSWXZGA4S%ZmXF13Zd"
    b"UTUAL`OtoLv}AVi@|@ECpa0|k)TTz?UK%Ug0^mCLmmO<vYvyM0-~Y9=U{EV#YGRA6&42&bU`?G(?4_ekt?}H{PPNX<Y68zn+M#y$"
    b"-I}kUqxIbSeQjdhwB{IdN3-S*Gy|ZT>m|0;Fb9@4PvCGnwH}l=wg3JvcPup6|Ng&Vw8OQBHX2SLTPSLC3u^Ez7-N9#Z-4un94`I!"
    b"M5P$HIXR#M7?CLlbU+X-*8}QLj(_=*ef8>mX|LyiL@1%zBS0O_47cdKIN9IfFU?qK<>K3ZesogI7fvdpw-xj4asR~VAD2d>lece6"
    b"Wpj9(FCHJ2j!$1L*3$(5pyz?QzL-lpv$UMS3;t+zZ}jd%so1IlD5m=4ik@U&_3Y7#20yjt-_7NzX3sM)mkX_1yVCNTLLNTZEPSbz"
    b"&d#zxq$|zP`nItg0@)Kj?Iq#ol{G^`(s<CC;b{8uiGRpf6F}$G>Wg>c*Q?Rep237nrzYVFrjkn!O_*U(mcGAw)qT(bEWKXqwX~{)"
    b"PCo6mzwpyqnIHCU?z@ea-nhBCYTv<|#J(6!yh04=SGC?pYH%bzuj)6oZd31cZ_e76*jECHL9e&(&hD>&(>sm2UeGIvS7)C>W#Cak"
    b"FBJ9KeKSD-w|cER{h`&kyXit9bzq0kV<rFU)vKX7(!N;(eXtx9j*~-UWu#7DY48DTcg+#v3y7%EXy4tXftIY5hCsg4hz|`W=HR=t"
    b"o@r~xbhM2PG{^6=I9J%p%IHtc>f=}XF|wE16B6Xon2*h5@#t9eg`Yw7$^DK6b+2GWDaJ*UgI|9wr2Y<LDCaAhHPQxe3Ys}}03>+f"
    b"7N*{_#$sX4hsi;Tp2I+^jBO7lV+uq7-Qn;Rh?dyV5?ZXJ{!UFj;?KWR@zk5*(Gd@8X|C4GITjcAghjakyy>>%40J$l2(892W6!5A"
    b"+J`pq^>yDdSDFofFP{L_u#j7wa-&r^%C$O;Uf~#culWSr$RL(FwT+<(i-8)uyL^CE|AJUYR_jj3U<qAk=qI%JY^^3h=zVLIaJ1SK"
    b"IGdsMZqATjJJ=MpG%=CX2f%#Ik+sn*2Wr5=fwC(TAe|X2Xl{rr#a<Y=X8JF%`|!Si4Bvs5Bg>o)ova)u{R?x0MJ$JS=X_uiGSXB#"
    b"r2+EsEik3`Rc&g{8B_S9a!|+@%k-BwBTK`ADeeN}c{(%J(^WD-7_@%i?7_5H!$eB<iY+~!R=#TgtE%;}+<)ffe~H~Kj^_qUs+j}C"
    b"JIGttbFqh+vWo%m*HslZiY)RLod!hUKUPi)#joka)LN~krUwuW6o*DN@yqefp)JjU4NQ=0_=m`^9J#hu#@MO;;}7}{{2oZES}3{{"
    b"t}G^MOIc6=8J9mi)_(Qoz`x?6p##1<9~j6VkPs&(Ql@}TfRx6$sk%HmyPhwM!FL@omQ1|AXeZJ{4Ge%+6DVc5s!Fg_P-(6eFf&vX"
    b"=?HqmK_VXZfgK_4;}+>)<>7iUwQwj{Um1cxvScAcYp_Z}i7F0FV3`2mapGSo-}s$J`0Hym=@s%`tMw1@l_V5?fpqJw2!K(*@|Y=n"
    b"eM}&jMB0_mD{PA26?c)>3Le9jJm$rWEzK+k1x;AWbC4Gr-G)F0N*%ZpRQ-F!<7uY&75T8sPc3AB;Wd#do+?WMfs-xng3)Da02*;2"
    b"0TD9VmARq$@RKuA0`Z*vsX-2VX08l`HxZyko?mxD-Iuf#RB41%?$n#juPR6g4wcOU89B(1ll=rRqP>=x1d3V#?mdIK@%Ru?+VUmP"
    b"5N}D`<q{U3wGbU<hd?VsGnp`)fn_Oen45vQSZVij3*R@XRBO2engE^;FZY3T4su<s*J!sDL~0~@K?BS+LF!AB$Xlh!E2h%)FYG;i"
    b"ms65x2qcma8({(|lPZa)xGmB{+Oi_&I)>nl<=9;1xGm5#NQw#b_TZdjH(w=m#DV~hLh&%aDWY(gCl(SU0@ws-@4-bt>tSMUl8Joy"
    b"Q-J?`q!0}|11)w0vFnFHH-^I{?8a3I14BIn1%t^{ygwEHx<e4dn~&@&aXHvEV6|1LXHwQcQ~(ts!%z%tP(Q4>xqL?&8ww_%=OxlU"
    b"8qo+<RhNmSLC*o1uj+~AS$@K=vw)wWH3nrWnF=-pQ#D>1vzfVMvMHp}Lr_@<X4NAoT|A*5X}LX$e}fI8f;V1TtCwm5G`C(NO+2ld"
    b"c%3hA60aq13f6)`x-lKwP;oM=CV)L=3dgy2{VLOIUgB=;lb1blSrv^#NMhiT5_Pd9h`ABNa*;^07($IG6o*=_v<<g|#agFQI$(Bb"
    b"5SKqQK$cERomKDKw)Zqp-B_<Cpp1foxq8t-T(Uq4ltq7EgTSKvW>^=<!W<N<__35{h-DEZX{19TOf$dI9g<e{xzz_bTpxhAYXQ{="
    b"X;KIbrD7Tc)s4=UiE7akAwA){rKryuH=5x_QK>YISz7BG4$I+J7CeGtgC{b(IN8BK2;PmC!PEwA|3P!f0Yzp*o4hP+z=s1rQ0{6!"
    b"z!F_qQxMOA8ipoH5zsXV)IvBHLm#7zNp(OXA$tr6;W=1hQ(<Pom$=df=5j?CMXqcBr+C)7^|L=Aa_3P1W#Q?)U(RrU{JN(M-jI_a"
    b"=4uH;1(0*xx?gH#R68D1IA9JnST7xW$y`f3f`L~NW@EWDUXon>c|vL@6@D+;@<97;zEoM<;1anUu;5>R)sp3dBtLmmNTpJ53P+xf"
    b"M~@Gyp3aE-4?l$FvY<5SBrzvbzlQq5PakOJyQcjD<8+N%G;c6rOOsi%)ZiQdo+n?<qS`B>1jd{?EdJ^d@vdDrjC(;ZQ)>qLp0~X}"
    b"0~f63eH!+{b}TX+xw=6)Addi4fCTN0mMpw~FN+7t$j1L!P40(#Q19O3W4FCfbKyyWL1lqEp$v|FWmmQkE{mQ}>0=}O7SWle?Ti@&"
    b"@9VI6fjnsrbxDleUq%pLkiq#rOLGSM9*Bx=W$|x@8`)af8Q2T6nz;Dfxw*S&_1ZlhmNc4<I+v}xmJSOU_Mtd#oD%#H_aMPMfHLPJ"
    b"YpgT>NV-fhjn+nI1^>XFY0?HFzpL6G@QVlJ*DuJOV9T2#4+rW*kz$H0hTDCo4Q)^kSjrj!g>`FJIhZ;Vc<o|=_G5+dP{;2{Ao4nY"
    b"U-Etv0PhR*0LvbF#SWAbzv60e2eef-Y7i3EOE$W~o-FyPQ1AQ<C~T0D#-A9Y6u#bKm{M#}28eP$XNzJ$tL``-2_>i75aR((4?S4I"
    b"^GgF@YnORcb|3Yp_TYP!yMClv2VPgF+|FSkr9AxV8^4P%YUp%dE14h=c!g4NekWt|%_@%-=T>TgXuQT9b)&r=CSKEf9|Pd=i8TY-"
    b"th-on{Vdo1)#8q{3gCha0V{mAp6T@5sTPjC1#@YWmB2s=*fH@O;fdhN5RFO7Ba0jC&i0hFYxoOxF)Sv;hcg-u+pTaLpP7cUUXrmM"
    b"cz4=cYxs=xCy*&LmT$E=)Rjg%sEwy3uso%j3|jmMOFKRb9SZ0(b7n7J<f6p|*uA^dP_)}6K6t3|%Mc}$Aw1;auX6tFG20PT6uvJ?"
    b"!NOb8zZUnDE@09fKp#wb<boDEr`Pa%W#Rb2*wu~OhPJY8&6&XF{l6pEK#E>3NctV5pHioS;*<U*`1dEDiFyW9GW>}Vhz{~;UdM4`"
    b"@o<fUa-qtrCN%0gFa}n{Ro1knVNqDL&c9?A#Nfh%@>uGr!pDeNNg$U4b!?!Stg4S0uW+XDRbhc##+;8=6Q}x^554MxYE=bn38)Yj"
    b"DgKH9`H58N2zc#jfJ0WRJV-y2T!3n4vJCS&(7pT!2p_5F*Q)>LA<-EQR6bA`AGgaCSn#*$Rp3HF5z*hvuZW7r!q>2r$T*@VGD&}>"
    b"jBme5`(LJ1?66%!kuBl`1xXyrbbCY*Y~^d}?}APr1BJed6+;3Q+x&4HuBnQ|nf=+!HSm=+9mldJ09xc&**^xpU5|H@gkM(JL;Pc4"
    b"6@0Q(5Z)eHHfGIXD6J2{+Et|?MaZbq-|_M;Z55>FabH`^Kcc`kBZY5Hbu_G06UaKqaHG417kyz*U*`7AGN#o8a@It83Cj3z4PrN1"
    b"xkAPl?<0isPOW>_u3dsuetp(Hzwg%W+BesFw{?#HkhtEt*RNVvH{H)$8v99`N-A)0h}BWg(a~hc7LJ)Qw?=>(PZVJjExQWzt$7j4"
    b"mQ!iak!>J4VM9X6fDVsJ#SG}Oq^Sv+fDMx@kX(t@H3O<F#R)lDDm?8#SWVucaPflt729x)KO__h0-J&~W8x`3fVE<yiYCy2RL!h$"
    b"KE%^~gdrnA9ct~1)^E~TWS3AP5t7!Bh_`D9DE-J0&er5JgQK$h-vHZz6ArDa{UgEF&%`O8tAD!bHg$xpR7|9`1Wm4Ez+3WqxN1ZY"
    b"0u?g)78J6ki&D|Vig<Rbi_s=dmE-t``cTGP=}!QXz2vgWVLr443z3$j+YWjr{NZjspth&I-B6A#3tHRENd}HfUKSoUv#{$Vp>isP"
    b"k|`ZH;A`F}Nw5<IAE6N0x9QbRX<nTHwv+&i13~3fOQ4-a?7`-fIR*UtfJu;mJI6WKsemf?VR>QxPbPYwuR*Q8Yc~+r-B$g+eR-$f"
    b"Uq7_E?Xz~Px!uB!5PChShV^%vyM}$nPKh9C^Yq~I!{1+9Q{>e%GRPpxf^H+b;BxHs5@6ycTml9uehwh5Y{gs1f7%?eS{Nh{Z>NKa"
    b"VZq)amX8$a-RV`zeBA|~TU5oMI8xgaB4(C6Py`CtMg&a0QeU%tuC;So)ml5jVs7i{Ii6|sS5R*7v#UGgVWh`NMTJhML7|wUOeYlz"
    b"^~4VKLkH*{`w5=UWu3*;T2YClWK{be)WyRmX^0N%f@gF>QRJg5)%t3JYFX82$8s4BLWawaAoTGSL@d39Qdm>WCO*oNXvOECz#$3I"
    b"#{4Dep5-O-g<`3EbbL~IYxD=OHP-5lX6r0LT@GY_kA>5(J5NyCViM%gB}jClYK+j&uXS^_{V<h|+=54WE(C62F*6Uy5r5|BGzg+O"
    b"XGhTB#JFq^Wh#UzrM=gVB$diXz+m_*s43bZzjxL%_x&3U)WUrjHf_eR#pL3S;PJy!pcFUK+IMS?sB$4l2i*b0o5E=c-X;3h7?-<v"
    b"Sn`>QxT&gE2pOftjKrR<7Dl7s(fWRv_fvvL^LI-{oj0cnaQP5$EN=m9Wg=@vjP&N<wUx@{%5vJolfyDF7-cKp2YLxL3U#uh+_N=Y"
    b"O^6iDp+g6?pitOrhkPxG6$VDg07&z?n2GXf<?G|=DJa1TdBeKjmu|!iq3}R!I(SSi_=DgJ3Lb!>(W`GSCMKLVVA9wL2EAq!hgj(-"
    b"LMjDJVp#DIeX5E_^d8Oy#VIRq;#^^;*vY)KcTt0i!S#cuoG5OB0Ceh?tAq%r%5HzSRkA{*-Ci$3a7z1Sk*#MHp^qXEr2QLlI*6V>"
    b"QXyD9ZBXDm4O|X5Z8a#_hG6>hP6OM|rd^M0_L<#w#I0$;gKYP~vYJ4p@b<oT$wFpY+vAX%IiZUQKJ6YrJx3*=E*>4vcqj24VADa3"
    b"DxxC!OJSpLPK+nZUcL(+Iy&nC@dP@qVSRJ?q_0cGq&(6S(9L0saD9`#lIRp^4wLgVsdd#-QPhIsRV`V-Q$2i<(lWw;<TjV_y~d?a"
    b"M~ZX~h|jPFC>&&aLX*9MiTc{{{AO!c>^5s|40Qe$oRzJ@@5rR#;C2r5L7@TYaDD(>=0KZ(u1WsqZlHmCW(D&14KUs7^HvX*V$z-Y"
    b"q;QN$YxJcEUlKSQ%Y;H_N%tLpsX(D`D`Tv$4Ky7G3KnE*Mf{RrIza}#w5P$s1=)3hyB;hD;UYy@q>M$Z;y`zX;ZkK;>R6V-=n6Yr"
    b"a3~9!Sa4z4I@-imX1Js&OO9m8=^)f|Q4XO<15Y>uU`6&EXmS<CVp$e0m#MHF9!W(Osc?IXX%K6byqqyZd=p6CSPNM+^~$xO>tsjL"
    b"^`v7?M~b+BKeM1;`y^mxYfkw~exKXV^F7Ow_x5nl!oZ|$9W_srH!q4$0KI7g3%W{PEfM9Pm)44u3E>OuzE#;pReSvE;Q>tvbd*Mj"
    b"P-M9XS7Fz8IWOh;q#9NLFXXaBhjjV<(5vSULQn_4OSHJ3<IxpBkAjS`f?0l@uWYpB>!DEB654Am830~AhahewLCUC*c(}j`3Zfz4"
    b"4^4`LkUV)4@(?uKz#B<F0;z60t}2-dk=i5FJcU1pZkew_AB>>2=)(QPe-;wjf!9kE<?UP5#Rt(8o;dEJ4fn(YH+J-R5r@;%xx!>a"
    b";<E5T+DSOjYJ^NIwixIvIMLVk-1Np_z~1LLk%LHU2WgF#O%?0F25y3gCU$Kf@k^-QGxf`#zk0hRK4yreRjQEIifJwASQD>_^fCBO"
    b"i1O5uBCP`m?7okRN709<*IJRZXzzVF@P0Q4_j7}S;f4ZR$|9rV-PgnID-6K<H}Qf1k!)L3%F%`b2TdpW%)yL?$wo0#Reg*ZJy>w|"
    b"Sr+k@T&M-4hWSgfPbwf0e_!+2zaA}EXq!X!*@)0Z<E8+&Bn#%@2SD>0UC4}~HxGpWgsS2MAWo3awM*ftRNRUQDCHg>QlLhQwHm`B"
    b"Kaqt|cw(%BXeVSlp6COul1j0N=lN}kmA9n>!Rq{7NKQo$e06@&&N1vXGdAZGvxH}9Ln470{5xfbNppiP8+brYVUb=CVm92rWSIK`"
    b"pt2qLOn7WmmHnA`X&m*slZo~zQMalJF?;NhVzdg82zPhlEGi{QB2l{+y+*E_En6}&_#KV^qSZ7OW}xx4V~*BS&?GQ&jWrX;fhS_&"
    b"iqoaOsf~>9!q;`Kw1oU=fphE%_R#X&;RB|uR+~;K6oCW<YT9INfIODaV=Ye5@&)<`e{%jOt=S8c&t<C#T$PCspAk!tp6#hzOK<%|"
    b"2ytn4p5JlEs(v^Yg#d|x%<DubepG17S*!XPSr`zA4)gcdZS+{YYF*#qsfr?Eg$RV`0@&DVbu*!@5nW~RJki8WB_4pJ#Qt75SNNVM"
    b"-I`&E&fE8+_j<9Gi8zGh5Uk4;>2IYof+MCkK12JdPFN}tUMfBrRfk$If!q_v4lJ3q`b8GyWW!e~ttG|3t|pQS>{32C*Wbk!lOP$a"
    b"7siTWutkt{$3S;DN7K6x_|;c_fw~PpkLyGXWr3##t7HoP(M1?w;TTvkYC__leT=4<kARP7q>U6>xw7h-W58^_gdC?8R4lScOkxM~"
    b"vrRm?Q4Tfwba2cE8<FpdyF<UuWX1qCp)Iv+AI*XDfw6GViUB+g19RTddJ-uZFbKy77-?un;qclZ=3Gc0PftY1?0;@fM$q1WZt?~B"
    b"XXpOYl85NLuV;XlTE-l~D#=U+?0i5WMHj8#axf-i`Jw>LVWh0_Mn;Vmj-88(HhwPXlMou3N0exFMvn>D-BF$wF}%X!nAR2(do&_D"
    b"-53>R?(ney@{agg^uCt7uVwG+k@xk)JF-}yt&yFr7nAvV=C%FSD__X_&Nv8Giq+)9bpn}wm&s{b#vfz68U7Zna9HzE@h9eEjvHy~"
    b"PH+9zYAECa^O6+ZR-w;SLfx^u4=u{yfv7@`o8MI4X^uU^5DaGp3w>h2KTB(Xxk#jW*wKa{n65Ok#;>wUb1l!ud}*TVg~qlM)gb`-"
    b"vSF*J)!XlYVvQ%0fFJ;j;gjW1b_)f8Jd1AtwBwx%3R{NVKeMnw{KYQ(J(Jh2^uPjSDOoPa(Zj#8+}XyNC>7mMc3fRN{kY7E6rW2J"
    b"hi7#~@7J&Xs2i`j15sTqkl{-EDv>y6B4kdkCz5*oBcSB~s4K*oa=5_zzhJXLK)4lbe_~8Wd{!m&OyFmnl0*^3)zDjW3>y>*?K(Gt"
    b"cB`~<0F58iy_66Z!d(Ea1v3O%^-l(@PWUt8g*p@KmB=W~fNkMDmA2qEf{Pr^4@$-GP9+z0;gk>H=4&%phB{{L5q<f^hQ?3fK?H@!"
    b"GG6R^h$41VMdwbxys0%wxO5U>$PL$Ukw;wZb%@$C7Y3?a+T~R(_i$B%#r^x*0zrmtJL?4?Ve!KIlu%E?Ju~K&&I>6r8zhtb2DD24"
    b"!e<5K>x<GdJp)uD!o<&?I{B3dp_(X=#wfeO?ttVo^T+Yy=NGpf(EpcHV}aaqYL1QRDLUNan3Oe{5o;2bg3Q06&VgiU1wsG}Q(1~n"
    b"#v#!`c!<7b;ybVAVT|1@2Hqf;mLHLhkeI3EuZQAvikzV7QOaE|3|lHBVqo)<i+F(S&mE*c3g8Kaz)atu%q5DxF7T_&&fI*~_p;Js"
    b"!99)iSae?-J^P!dH9bv>9ND)J#Z_Ff4K$dAfJ|CXMn<(ktMA3wg!O@3oJAL8u$4bTbyTBCs215S4t$RTM0}>;p3EnB+?M5y5JrY}"
    b"g?g`tw9Si$IU%1jdUKTxw0eVQb}`cmsKG_Y>NzbK^2H#%%5;J)U6LFumKa5`xb^Yj5>!-7VDn_5zXSII58RX3KzrU~$6}0Dg70yd"
    b"WxC5Xye30Exa8r@hx;hFri|${sWd<fMJ1Ti(38XBZg(he%^}86!Gv+aKsAF*CgG{^?Z?au(~5;I9XQw$l$-X*F|D8>*6uO@S#Oz4"
    b"MZD(&txy4>J(Hn^Jqd(#FDZhY4RGb5H{oCKA;6E(w{)6jGSrX-MF<Sbr&7^GWt`qu`yd1-B|%hTTJwy=)dYIoEHTvz%uAXgyxnAN"
    b"ZpJuv#9pD2<U1Sha7H#*FVWHMB(!Sn+!gI3GCN=66ee10^t!or_cjOEUpP5qK<NarF36!vkgweH@z6mj8toi1GX;-K(ZE<GGb6^9"
    b"iPQVwoFd~x$23qokNs~J1AmS(|66BeF0lE$|8eZ`=y9nMJRb$|bESg@@7TB#_zbo5o}F5RQ;z@mXlahc;Qi7iE>#rOQK8<o@_0I2"
    b"FNMu(kbkGd^4<}j)i(KTc2hV4#swuX|A3-^uy-%e9rhnw1bGPuiId*Z#pV$nDhIuwk@*G^wn_cZjVA;<cjfOyff{`X*+{w5{Dsyg"
    b"bqqX#k|eWAc`CUtJ#M48XnsW$jNLybh#4im{sjUgr=Y+@v!jp?5zfneH8EG#Kp=y+WNBAcmXm*$mD6k0HYE*Lu*lg;mG%rliJ*Zn"
    b"f+Wn*TBMKi*{*W9>lmO9NMI>(g>ppU_%&1IRC8ySY{`%{q##+$;0UFn8QjB|Q&D7t{GAF;rX-!D-w)uYxS6Q>SLy1f=tkKQUC2G}"
    b"J5IzSA_}Sr|AbIFSzNk_;BxZ?B&mcJ2us2byS1e?myUPGG$}Ts2NWz(nM9%TWi_GfWG2YkCZ^Mv8UuWQ(a?*fg^uO!hL<39bEQb1"
    b"J7(FPU^Ng&Kp#mj@b^#eWr}O#|EE;2C-+b%g;EeHCkl8{sXBQ4gkfL2{)V9P>kshNGn8UAzuAB8#_!X3K;#)1OQj5O3g+I2i7Yl7"
    b"u*Jcf@aaI=&CMm+3l}*)qTIHc@`?91R-&Ic{b?|$gQ#DYsLEjzkvT~T105ky5-aKEUrkWH=S0|9$rY{rtA~cG9!022$&=b<>*>&X"
    b"lBZF?1=6I{sbU+ZPU`bkE8IJgJ9xkPJ~Wd`NIvhbHx<x+KdMN<Es}Jwkke0LHkeW|s&Fw-cw5<$S9WVrv?7($+EF;8P2WER&(k$f"
    b"PWE`Dj5e23hAYYe$WSUH-4B7{P~3K?n~aAC$MBPx97G>T!$@Jv^tGQ#!LX7Uiq%GRyw~#NZw{~cJBMh8Ck97+oYqcuj@XDB>4`GZ"
    b"*MEATd0)NX*Y*lyozXw!ua8y192C!Zts{kbt0%%y!E=5T62lc{-nADvc6GZ$=lBJOql%R?0SR-UAl1er%L(XrC671a=q5;sg%SqX"
    b"oOqyM;i)m}4-L>lt<maKt7wN>l1tMQs^ATga{O4yl#5SqHHun=B33C-9;GAgpQ2}aSSqBo<3L;Al0k}?q0ua=wL$@#6VD6Y^Ro8O"
    b"C{0$Bd`mr3!HQSEqBNV|TK~i=dF<6c_MV<>t<D(dj=btBjw0#DLo47TjcD+rt-n9olu;M*9x_T>!9MZ|Dx)rWPYYYC|LpkQ`WOb%"
    b"a8&HlNN@@e#0FUqAFZ;p2s^*ce<+CH**gjjgvqD0jeG*QC`hD5P(a{}ML>&iFk=gw_ou>`n5{LN?Q*Ykt^ELP8Yj^lTE;5qa)uw4"
    b"%UDNVE-*Ezuz105K=&c^7l;j;63USA7IEE$4S;wmq0mg;Bh{F3dQTOc9EV{=(cV*$T`&RclN5pq9Y>;UB=+05v7%5+9y8bh`mKgr"
    b"A)gPgG`qZr;tIy7)l?8+Samyl_V_Ob*$kJ)e3jQm>-k_+s<H>FGBTP0Cgy<ol>#;u3M~~P7BlkMxFz7j&`=%N5D^RwL=pqbKCpfo"
    b"*$=f#JW|E8VbH0z(^~;I8E7_w(7pAHQ@t1*B1ezwJ2<rf_!dY@VT#4*%Ash<<pPCcXA!xApNwe?Pkb9m-|?J)J`toJ$r@uegg`U#"
    b"EK(UPjbJY(QaJ8)BDe;ARFoHkT*G6;&{rCnK+Kwo1Ci&06d5AhozPz1xAy>4&<1Ta#W)Iya;ZYTgM21T(CfY@2=PW3MPFFVJ>-oZ"
    b"H3>#US<w=YPvnW6TW$r46r=FfHN}k!4N=gU7_-&m(N|Il_CcV^6jH7{Cx_@6V?7E`%6k=}$iZtPxT5`?z6mdHZeR;N`Ea_69X9|Q"
    b"$K@PF2a_jK?eabbH<<W#>ALE>TR<EhT~axUrWE{e1{1Z(y{3h2#u);L0uHG=cRsk)zYBo9*9G<UKSQsJ>gzZBI&R$@o&E&hj?vuY"
    b"bOm>J90>iLq^^!rQGNBpef_Dux3JIN8?@4H-+Px%(S2Wx+MC@?I1(Lxmau(gXM2~I?VSsI>sF6}41RXAW$&dObNU>yTZ%*7<!}e<"
    b"{?zM0q3R|d0jIbaB6`DB_+r@;GmAlP87ELi;=q*#gK}mubtvxa2+N2bLXHJOoG65Z2J==?Boweuc7yGSp<CfpC)Novrmb6EnCxQc"
    b"Qxql&k1Zez4foi}KXkQ7Qjj0jP$(((jrOm?ZZ0|8iVjA}HlgG%4zZDK)w`|QM~vK9XvsiKKx)g7Lt^t`gwXtN#t(`7TdC(yG1uZ2"
    b"<{I6g%i5IITq9Os(B5uPR1I9hFGg6mo};W=&*V^hGV)pkY>Y~2nDqkw1v2jFgd)Ba9-kIJd5N63Kac#ci}}EBmiCLD&5U(3PiPX="
    b"{5G2TX65O>Fhu3B-?MLQN+)4`hzCb^t>yFi$o(w8DMVBx1uYq<9#j7~;F&260W_A9Vp=QaiPb5XD;_ZqEEK&rj5ME-j-PW&`Jylx"
    b"`T7jP4=D3fZ2*TpU4@)wi-p+norG;iB~I+Tg`a^&+!Z7rSm2!RG|Hmk6jFyM<A#^*p5x=DV}=pXfbo>XCvHOT0Y2#m+jLeGY@a_R"
    b"<9Hv46u$j0`c^(wk5#nyzH^l{h={(|zg7e9k5ADc4(*)47kJzMBLd^{?i++767w>w7}(8V5{-Mz0f_Y<N2Q3Yt*!|xM7k=0p2W~6"
    b"E$-uzBB4Bc#$iF{VeTDV+ySyIl;X%TUy342&#SnQE~d-rqe!Vy<<)rR7L6<sU#*oz+n!!f6i+zn`$!&M_-eDgWV>wTQha1^bCBo*"
    b")`f}(mQZ#I$0-FcKtak?V`7k4+>OMY2*j`uGa7@g;HMsJxYR<%ngCsua1jP=6gwn8!lEntQ9LqkU@?2RpZ5ouLXaawV28z=C-nJX"
    b"<6wkvSrSUZ6P?emk^$}zW2Y;LQ%_mTU`B$2#Tv0y$`YKvZv*F8mip(mQYW(1n{A~c9ANR?N$j?u5)3J7u9YD|{9^!68$;1EZ1+(B"
    b"If?^Boh7`RB)TQ9wG*)*L?u7J-cf(IK-lYEwsXC1Eq>f_tw^qZ)5)~2uA-M&kWoCvP<!bwZh<bI3XCKwDSZ!&bU!^RMNQO+U?zy&"
    b"XuF4peL83Mv7p@?{HDWbIf)>p(2~vcMTf*0jl+HnJ(QGjGA;JE($9_+ukQC-n+Pob{?@|E!rwZMqZp#@zrjsj#fSHJTYCyCiRu?A"
    b"Su&CSUR1u%bnZ*#`O%I&Z6`sUwXPeju&#xlU&Kqk%L5~vGMt*20({7W%~&oiye)5FU|d74c~w)xp|a6Hp9Gd>gcjZF=30%~<z<ew"
    b"Y4+!)re9!><#cD}@Kj06@Vr~ejPRCF?->_i{Qj&Y&uLI2Ln<f;a*F%$%3K6<ZLxLL=iIiBI~FB!z;PuGgVjA4$O%ul<GBw*VM*vd"
    b"Hi)x?Us;Y9tLR~%(@=)K82G7SYKKI;#elK^an1mY%?hzls056JLP^8S@R`%kPVLYe7L=LgDvm2yAsqq?KOA+a6~hZKRCHoRjN`Dl"
    b"btFD$fe}C(DB&M(1zZ{=c0yeaVhvl_J##|$5h|uPaUp%tbKOL`4ZYc*uV*#j-=sKm9#*xGA$wvt#%i^69Z)fqAJVRlcV@4mlGM5w"
    b"SIQ-UAp@7ed>04AGPIR7_<n!^8@SS}rJp{-0EUyBECz1Uk=IC`bUz$DIe;fgx;>|u#-}NfiiD%u<{+!+YGuTt!csT|vNscvDUc)l"
    b"S<%50%0*1bZrDfIQ8mN}Qej3C<WG`2xI7APhGN4Q-oZ!nTE$$9ffxxH=<ODwU~l${ix${C=Fwjdkq+@bP<te@S1KC{4JPQ|8@L?D"
    b"?KVI^$lN@N4EQ$eH#I5<k#m9{y7Vv-mwe@6l3GxVj+UcS9g4h{S0MQFq=Yl0kmt61i<>J(?V~72(Q(4zUxvxXWFFfRyzZNHov!JO"
    b"oO(<~Z!dIqLI=`!s!25x0uz(2=Nhe3_M~)g{Ny~Pz?3tA&BMcmxPJpbb@w4hLr!dJkkW%X<U(@FcW(@B!oY&ALF0a5OaSJ0%R6RK"
    b"gDVinPn7LUq<5l3rtlbDqbUM_7%bgUx-yr`^+HM8AOpb^()VTY7pS5<-zi@fgviCQV{`wBg@Ut!wztvJ{sG#PiI+V3=E-Lfrf5K{"
    b"fr<Q&%e&yXvu*ULexYboZ@PR7RY?JeLB7~{NVMSKX!OpHTmfO)--a45SGm`e1i|kRzeA=9FW7h~YERZ9J6#N7kii{0g0m=HM|nJ9"
    b"vBw0u>#v;zZn_B)Z#y^b>$}93@-Y7lKUeB>TYCGtch|jd&^11thJIDMYh1)Pq0G@@z>RnULr|6s;FH@3G34kS{x31;s0kFjS{1>!"
    b"B0CmoD#Ggb&GVLmasNm?2I>)!+>HYPqH4JAV6m<yI`@|yYi_GCj!BLvJk+kzUbN~v3{~a40z#Qd#pG7&+s1OJi%Z?B^_yC^sdu_J"
    b"XYI?DlI&Z)Kl|jqjBHI@@>BKh_|Z(vo9t#&uO_Z;nypLy=K3=3CMXisbQIN`swXF=-K=%`;AMbU$Wq$TXedYqq;{%_o9mW-*KT~&"
    b"JFTwXZQZrIt)`E>>3XWqjmwr^Yc%lcs#XkO9R4Npz*mFU(Vz_O30Q*YqZ<;U`%qW68{b%Ee5g}>benwQ+zD=a*v;4I*7@4{KyXu<"
    b"vj|qF&}`BZ5L1ttO8zvaAurHesfIGP_X6r4#nxv=R87<`ZyFz4P0qSWD-?IopfJlR>2^|w&|yWbYHWMawYOxi*QSFZC9Kh9p}4g6"
    b")X;i5)kll5p-+Z0>rdymj|rTIEelGx_;%K_nX!CHrXqEtgm|40M-;?EJT60!4$b}=ue@^^j$ah3qm%&J(9kl*a}c1c0fq?Ln3kB+"
    b"R2bBZ7odumllO7sEoNC&-r2!IW$<~B6x{;6z&PVJUcr(;eJVklDc_GVqI)aoE1u%{YfBETtSzQh;?wkPcUhgA=Uo(qpqNg$@W5CY"
    b"cv%9KR<tjUs*kAz9nKMT!vyChkz;<ZD953y$X{LFpc^Y4_aSQFQQ2|X*Uopdr{EZ&2BQ`PwdYS4<repm{g#66O5okmzZ$~L1{OzT"
    b"!@fQA)vI5$%)jpgt$EjhN$VZPucBx_78gq<i8)=inp#dAVdu2#)<dhSon6*?7b$3@M_UADFIxWYRE~1C;|#R_(8|TP{ru>pm@k}E"
    b"MsF+T+vEO;(LXMYMkjCImdfVvIA1(IDjh=$&Wn@%9sUB%U;)*Kx=77yFa5uCnE0&ol!hu$&>4tpExm8D0Bl>M6;5#uT9p?kOwA?1"
    b"mXn%Nc7P~YT4M{-Y7j1XyUTTNuC)LAzqBi3`5o|aVOi$<yRo!LeWcn}e+}>ez~`OIr_x~-8lo$f2bd}a)7lNz?4IQ9YNVHON<$1v"
    b"MjPDJT$x$}c6Kz^v>#xj=r657_TN0suW)1qp!9A7w(Ta}Uhxm2vBdo%fd=1FtJq9yiKhKL7rz_$`_de(#P3>@xpty!jVJQqF&63)"
    b"jfy7)eDblQw@^9so^jQd13beNPg_`WCVrIh$CdZv)gN)Ru2O7`b_^vI2`9}mX*KyPLt_^*|F4>9yl<^CuwbV{+%+hlHeP2bE=|>p"
    b"G3F>-iSE`5zM%5dN3g@Cg)^SB=7St;!~llQJDE<JGcqnGI}sF%H)_}m4CVz0sEY52D2(%eg>oD#_X?lRpnzx&Ir|F<d>LafSW`x|"
    b";>p#;4@#D)IhK2OiAVx-17r^raEBnd8DMGzu0*4_^^??k^gST(Pu+!-c>+})bNzUCr>y&+NpH*kLN|z3i^1eC^cY>o@L&HcoJ$+G"
    b"K;bq8AAbRIbMRcpxxBxKGdC8_#CG>$Q6<<8v4C(?J#0{OJcbFfV&35ZCun1cc?rThH5fj|NNYlV4_@F*PceX1ngYEW;gX5DIX39l"
    b"c$y1QIGCV<yFILm*Fgh}Z&1SI!X>3ExLe~Ft)*NyJc0Ew#S=YgTN!BwDk);(KA;mQd_X2<C1cj}1Vi4%*eLK<0U~?}n#6%RTQRDz"
    b"oc>H`xbow-H{wUMpNS!dh{+A5#FG{aNi}bT19#)*`ffX*J~{<`)o=BWK1~TUkdH19BveJicC%PhBEmqHXME%j^2W1b6$9i`Q*;L{"
    b"J0dwdpNecuiCy>OsiYRC+`?Q3{k9Jkb`WWGN~*ZSgJnuZoa7cV8paH|9+v)o)TV=-7BK>RpN?Hd645pM@!E)lBkHVF5eo#@<(19N"
    b"vS%;PS#+LodKXT`B*ILp5vWk6dmF|3*%_TID{~vJ>9J24;!+AO82O@dx}C8GibuHA|HOiFi+jC=?_=DX3}t9pknF<vaQ7`A$-dG4"
    b"mE<YGqfHLrqQ%97b)QAych_jeNd7FL@3m9zbBp885w%|&X%`z^Ax$*tw80fk?z}r1gntB-4PM*EVvsS1|DoHlJh4!vA8Jqbp&f97"
    b"zylJiSlKm)Sx!1RUJ7#n-wjDK#G9AQ5;=XL)?^+;Pp;?Ij3K5%e5bAF^7cT{6f9yyl>^efHANGHNNmmfC95B&EZ35pdH2vc$>)o?"
    b"_TBMup_IG3=$({~O1Vzss!%yDdPv~RuneP+Lj4z^M@VFtJ4d~)N`NMAGg_eGOtvqc^^N&=|FfVtN7px1{TD0I3n^&FB)9VQ28DdT"
    b"{Y8C1V0tC>cerR+sv|Q!RShRYGM)_!bA9VxAs^4+B_!`k3yO;{2@#Li@^TeDrhrF1A`O>IB_N~y<ByaoLmIBV92*NCFXPjQ)g3o3"
    b"rDZ$hWV2sQohAUvnuAr0sNu>MVi$>+a(fwg?Vr}j9dPT`7dqAo4kQ9g-Vmv&z0ermz@*%epkt?2Hz6Snfh1em^V%G`*Gb?@R+aaX"
    b"%VQ>gLM$lmZW~-71cPt-pnNI<FJc{qk>VOUlZkrm`eS&c;a%ewO)@Ve0Ii@kd!3@2KA-JOpnK+X@K=#<-&s2^oHsR?*Y|E>@?nW<"
    b"KtWGB#0RJx)ULSnMP~1qQaW+XSPv~53k2FT=VQD^ff7&RO**!=LOTxm=efEs>O!#Rd<S)Cu~^z0YbN#=wJnKV=7)Hs$b(LJDi9;J"
    b"D*O;=rpV(^rtfAED8f0~&odsAZfkUELJ5dv?SDagNBe3Sdo&p)4Z#aTK1>Q_bX({8r*0chm9VuCjRck+5+O=AQjCr>fZ`*ciWA`;"
    b"_-7WFF{B$EP!<lZw*RqJ=8IRyqFWXa-qS2)OK*yT)Q6>no2q|uV<tbiNrfgf7Gp%muRYr)dCC<x8s#w5?yo;y-+a2(k|gj9rnZA8"
    b"vD>b05}%}t=(H9XYbqXh9u4EY);~>R$~NvpfFM0y11{waO=qyQ`eu;&MCpIfrMc42;xxf{5htTk>`LIU5~tn>Lx@RGOw7<b^+=p@"
    b"ifVPZsWjhZ<%p*EM?_;ZI8lhcrxSsx7cT=(Bbt&od%@7q_R+n$)M2T&d$8r{y^C7&<`W%b((!Wbx^{VUuHSU^&c)}%A3@>&ve6_X"
    b"rz`XK?oRThVrFW6$4I12QG*h6L<GDsN7pK`#gT<wN<_{cO}$QA6RE#>qCT4FNz`oOrEZu$k<Iq&rDHGo9=VBuj?dJA&>cW!5eBmH"
    b"(pXHa!7f=kC^Ny_1}+%rC$z*tB_CjV3`STW6a&>|&{*I#jW6z{sEe{>FuC<{*>}I$zy#E(qEs6F?E<&f#>!Oe&_%@~Z35~DLd?Vm"
    b"sr1ndYzv|vvAlU}jA34c@5fV4j!%e=u^WW(jUQ5<)qaX`c88tyk)Ko|g4_Moy|PNIG=9+54-yX(yF91T+$lwANOAv1KOgB6;uk*x"
    b"##{g|j|Kr1iuYO&P6d@p!SLSiA4^jG>GIT*Q9Q{KHMn#*1&Pav;h;(7mQgXsh2yWO?9fDq$z)=%D3?wW=>%u^^<6kFKcN=#n{xg%"
    b"zd6cpYbVM&ab-9w<-p_yXtsd|HPl5$@N<|HG)~N@EQUIWlN4bLAs=^+E|mPKCKTgZ<0A}vgaU#m=3_+U6fd(v4}J6@5;tqy&-r2!"
    b"et8Xb-%(?0@!Z{uc@q`}3`&`RW_y%zY;;8d;esyJLTn?;!(4ZQ+0hB+&^9?LMA%XA-b4V9Z|=f@K12T_dpSdC*+3DTPohY3#nWR@"
    b"Sf|r{O%ZIfkp>87Vd>D#6fghyIa`Bh2TwMKa-%(ErwQ_xNXi0u@o_2@xbR%<7sU$YXS~|}h}XyS{~HW7&Ie=<_5=!ZYvumYD2`ny"
    b"RsvfFmVGjH&zurr!{8$BC9<(4NY;&dk7K5V69-aQ_)g;`=7H0N;YP%jsmB3~i4beT!ta&zM*(RLUMsE}@fXUzc6_ErRft6R;!Nqo"
    b"2t&Hq;{wqAnXb8K*{-{z7LSgC==xuwG%^u*h|$CY$9G-6DQ~UBWVtudIx;o-Y`vnZ?X>n;S}+qzhK?%(HX-#AJ`k*kV3H}J56j!T"
    b"y1#i1lQ$A5<?dx97q!c*)?SI5d6nk+l$V{j+DhEiE0lGc%v``p?tbfPE1TN$!Q$I&OW|asbR}H?Z^f@-Yu?Lc8m1DNo3aHXFSHyq"
    b">JDR+zyM^?*?>H_i!m8+B7s4nR>*6<+tA`65&eZ3TI}8CTRUgc*stqo3j?M?QfDnCqKJP64YUcZjJb)|G~onwo4HS2mBe>rL>1HA"
    b"pb+n2;b-7M5F{gZ@2>0J)eb*(cLU<@R{#^izb)Q?<0s9+7zcZrRB4N{VFy`#e9EQR(b4ua0{S1q*f_dkW;rvAAc+~Fg5tudZ|?(+"
    b"_pbsj{WgdzQRS0}e(j%HL}>T_KC4==LMh?la!BK~<U>?J>D-1D$)VN*86Jf5NQtx>7)a@BsF;5vmO2vt*ng#OC!A0fYCUA03sq5N"
    b"7WZzz1nv(obiE;bozv79xAikQ!gh3Ve=U6w_1<Oep|ztQzwi}wxCp9kM4dn)u!g&Lpv-*g=DJP6{DQ|;^0Vi3a-!p<ydRL#Ht_{3"
    b"xKg6w4#|4>ZEH~>(Gfpb4r9;}ln+&zIXgC26kQZgWFhvni^5#dcQc^%U%&5t#*n(-P;Y@R?X#aH1gscA2`-X<p5T0g;+u_<5{uhX"
    b"hk9cxt7AiPO678Uj;q#ec6F#1Ka>E?7MW&g+KHCvwiPxrOWpC`HjyfQSAFK77`#+*#{bmZc3U;zAQ6iojs5=A^m^;lKgTS~?m1d)"
    b"WRKC7e|og>10_x$mDUC3n+0Vfd>SYn-v7;u_s>tHIQNMfU<k`UHLZLK6g9D)V&`xDe`5ZG`+olGPmj>IjLW=?dv`aTG_w%8$;o*q"
    b"B8VifoEd1WnHivEO;H9j{nAD3B*)7Ek<8ByMi}m4d5CUoSE(oqL||G-ZbTHt7+)UCo<bZj+V!mQ+?e7$P_EUkX|6EFVs250Pw(^f"
    b"-9_uJ-Oy^S9@(;T&dYp|VaI=x;x3w3ZIbdd5o9FHcETrnU{A~?UL+%c6_z$MHSu}G)m8h3V<ocMwP{gmXyMeO)tU`zOB_4&&541|"
    b"Md+8i)Vg<<ngePxh^tQ~=r+q7f#R4;(5tN<Lfv-M?5BP++b>!Zc8fl0=4j;mZkh|_B0U_Nv>j)>n??DY9i`%xH6Ms@?w#iy0$)`v"
    b"(QNk`H`mv##+@4FLWM?4kgOw2V2E*@W7?v9sYj?=ne)MmKKT)8u9{F2F)w*ybm?dQm`}rh%H@`T-#Okh2U_LWv~?qFj1COZB^v#@"
    b"b)%odA0VF4Sp6WkZbUi#0jf9ji!bpb@XB69mi6N+?41;WXG}DtgHU^S-#gWwRyN-9+P7AY2I?;6DZmzaMdIT^G0mR;XbYzYg=|z)"
    b"#ZzrDn6Gq>nZWi6Z%^}>lXpfjG{qAQqY#`ISf?{#7tRrMDYZQw`?ED%O|+>wT9Fa@R4xj+R&c9A2fqQS*+aTi%`}|#Qq6)CIpG4K"
    b"cQ<#nOZ~Ea4J-YhTCyPSFNlsmbU)+>m@J-%i>q?s>GiyQ+3f2Q7OWvbTag6iE+{op5s^cIzi|!?%H*H=rrUq0;yam66Ca^?5~aln"
    b"C0&y*9*;eh#a^$(bYQmiCojV+4bxYQNvVpB1z$T;U;Blk8hR(s$LEXnN}M<I0!w>WOX3x!1NqV$cGN-il5W`^>XT;<jn+93X7G|Y"
    b"jR`VMU`)2HGxBuu>NKCtq3DhuNA-k(f6`aU9O{6Bg~V3k)J5DLH7A5Ru0vm=4*mgqcsxe5EF1_Zv^uJ=F@!ZtYlh>#p*$YEx34;v"
    b"t*h2G^5ckF7{sVACNDozhla9TO?|jtnF7~%wlCwgw5NQwbabk9+Si%O)<f%3YqrnZunx6{cC&S(eQMvqa_qS=wgi3-!<KTLi_bEc"
    b"c))udg>L!w_XnKAjy10@t>M`77jAU!Gp>=x^+WbfYcjv$=9<A2YnTz6Py6XHd)aD4mfFIa%QLz==>;~|4xmrme<@aYY^^vr3Qg$G"
    b")@lxd(E)oRbA&s>ZI84E=n6*0xRe}CFgOqb(sT&gUypK~%gdacb&>#p&C#}hch&5Py<Y>=2zO!hRUVl@O{*sm*)+RPNxnfUF%~PN"
    b"GVBXeA{c;(saBzrNIs@>_^xGYhLZ&#B|sY@<BLN{qnNw_6B~2N#XyL$0Y6W|YR^NU7e3je)9$o5r2xhk0!o3;`-B;-)6qMZdh5Db"
    b"EueckhGJ%)WQSq5&%k+M6hmW1Az!G>Cs1TL(3kcz9S;VM{%GQL8faKf;g@t=9e$|;U9R+rZUP}jiXmL!iRwoeKqjP5{AMcU%~Ql1"
    b"25BO>aKzoNRN!e>0h-{5Q3>`Yj&#F=-b6fmiFh`$=yF;2DDg4r9+wvA|9tAJj89NVCl!T4T$Z>og<4RyQMn|TSeD~{8l;T0_C#Lp"
    b"{=om5bQk4yK}$yO=FW5V+(j?<(91Pjf*%kTIAphbUhip7_H<>8{ek~@$`QzPM7<|hYiK-85&tR5c7!fm@QMueC3p}v7|vgkl*ww4"
    b"k}4dg?GaIXbSgQ(zlujkq;63D9BeVv61<$q2E^@2WGIMuHZ*<D(wa!?KpFdXUgM42Ml!_(Iv%n|fW--jg0YI~V)Ho&xjvJU?%iXW"
    b"aGs>_+S;w|1{OtVac9D<hLzL6dJZ-cq0L6J9sgJ--dHDF$0``jzGIz4jFl0e3AY+IR+qU28wpoXu^F7&VbBZLewJ-Y6k%dk5dx76"
    b"wwG3%>QbR|8d_EMGiAju=ig$eR!OclUl*9ot57(KaP*2MYfo{O1Wqy{<z6yD&*+PQA+hrY61_r?S<2NsOomoym<=Ds>;SYkV0`Ap"
    b"335hnhrstwj$nrWfx3`2n3=1I2#lt^ROIbl8qaA`+ro}lc&mFxC`nX;Ze=m>4hw#mB=s=^Y(wN+ftMZwW{D^w%}U20wbiv-lIrNN"
    b")fyzqoKHpodEh^k5Pu(|od7q7|4r8c&C@ijufz{6_j;_fR#7Nr<t99kpTtBL!Z_Z}3uJSY#%HV$Cr;H1eCTDcGV3YgvZS)Oii4WK"
    b"L$$;y>PAO}LZIH0>@@l0-eOeDmjPOM<@WvL-QqzngKco%PjrZML{+)Z<df;%=oIeT)$T#7;Im_KM}t?+$D$}fj9caFu6^K!r8v)q"
    b"z!rkV#Bluni~SecCxqnePeqq>^8rHda)!R*Z=3{Q!aykSq!vI-MQy46772Aw-rxR?YEQmuPy1GLsp)HIKs!4O)ZE&qI<Q0jMfBkQ"
    b"avS?~Clu;v5BZnc)>EJ@7p|RRf=Ec1ThA#)hk?O40qsEO0nA6jHxwz+ABytA(jMqvm?p-Y<FUR>ONCDc_S9Zh^L~cZpj{AMj2vsj"
    b"8d9!6dQzv>tzBM%%1Qz!>N}K?n^nYjG)JhE`M8oBJS!NWkDyVY+s3NU>{ckjpE65`!NP^YSC{=3j&@69J)uWBIgXG;mxb@HqlyNz"
    b"2kJE{nJm-dLi7bRDQMrMwHG-weUp}wzPAaXA`nY^Ua=Rg8c$YkF}zfs^AK#1=F#&Gz6A-G++|*{zzY_52~wp(G~>RaF!<(VXnJlp"
    b"QZxvOC!|Y~dr?4!*d@n2(qBLcNg<cOJ_=iAw8=5~g2LDf-fZuc&gBAw`s(*AkY+kp?tu!S;Cm_*As+&iIBy6aw}Y^0NepXuHV6kl"
    b"Wf&$Ah?O4$>Ar*t95xx2s2KkM-=nemn%4LW`iiSRib})3Xjee1=<)_S6e?#k3zMKYkurjVS{T|Bu4=uHXi@OU_65eXd4Y8`gLUD~"
    b"j=Q4XeoY4-74i|!3JM8ZKTKKy_%D((^x+B(N&Mm6#|68PXDl6!2-&=Hga8JhiCehndS74RmtbMpc(Ek+^uXQhf|kioio2u5gOdph"
    b"gr6LW0bt2E!#DR%>ncMlOgs^FUjmG$zr_27rW6Z6Xl6+yN#ET|CH+f<2!d4NWPb^CQ#hgAFVxB#6gWkG5#o-Vh)7G8DT92$e}?L@"
    b"`bdW{QlMSt?<Rv*m1y@Z{y5o3AGql?wG!<STraHO1_y~cx&Zd42RT?T>3|Vd&;i*JkTY&j!BH4)iXXp-$4}nlp{XvbLNTz>(&BND"
    b"cTUWp^$h`HyWBf^-94`>O^E|B_BD}bk<vEmi=8El$=xOA-qGAtK?5ab#h);d>_ypyy};w3WKh?km*N0kAZMGQD3Dz@!mbseZ*5{M"
    b"66DaX3QiHu+5xMW_uLEHq}5bNX|H{PQ}}$On>h76479|#`x7~5qVE1IM&ut&T=d-cB`p5n{VwD0X3PD36jfhEk~kOf;Vq(ycaEGm"
    b"O~91vckQe8^|{`<y{}=W*`D5RwrZE{FRi8y)TB!pi_@L{;YoF(BNn4{Uz%W2l64{W{qRe3O<~fPI=ZmuyB2UZ<l$k3!$OZdLS!R5"
    b"8rFl>JmMgMK3y9bthw}PY8#ZmJW`AY788IN;|TJ3J<or3N^uXAyBm!M%Q>0VTvNQ}o<d5QPGv#yqUc1&ikM@=4_D4d*lzJBSzOf1"
    b"?VwqSY~9~{;?(~;f_lWcu|Bbv)(?BW!mm(|``uC=Ss4Z-QR%0+(rjG86q{s7N}Q^rjVMo|GZiOG50!t~QeJqp;2xPcee_98X`c)i"
    b"RhiB=7xvUxay;z?Itu8u#$EfNrC;8BiaLf{OkNxswn+9YNICw<(^}zb(0!>EbeW$fzS?Rwbaa_STNVT4uXLH>6rQ4i_>Z56jON_~"
    b"Mk-Fjba61~v4l<=*o7B59EE|^(?S<#UPFB`n10vA;g(=mij8tt?Fna9ifmvKcRuTD;YqYWbmOc4w5`7AP{))5`q1=MWRi_LffdYA"
    b"8c&$vdYl$f_t5ILG3>haTdQ%8kK>Pk<*F4p<LrX_aeZpQ-EtGBURq=CX@sAJq(`DJ>DIKB5CL7vDR+=0W6(qid-1e-kMhAJyxxhn"
    b"cb<(dw=kkPUsefhSV=<K>NIY(h8JJZZokve!!v{Xn<jFPb}+-!Ur3J|oy=D6JBwUI{!w!=_+2Sh6lq1FA@m+D<SQtlb(`&GnxHQn"
    b"lQVPSi0yAE_RY;_7|MC?tgVDjqyouAThNU+@S=Mb@21=0aQ(EGa?(pyiuYk?Zk{a3*0jOIT8Q)arin^W0&g`~uxGP?wcSMUQS7kL"
    b"`VNXD4kfGArqfU?ET73>3~W|A!<p88Yj?c39dV1v7&&l8CVl<TZje%iXaCb@<Aw8sWGDz%4w3$C^tyaiOjY1D?>_EzYS-)`&d;D%"
    b"uV{t*irnXTzl><Yeco*K+UM6g4ou8V%&~azES$(W`qY=Q;yV+gcyt_Dz@|iGk*@~MGA@tR##$(^Tp(u{_3dsn`ZsGJM7jRd?khn5"
    b"LQBU0{<+i|-9}Dax!_)5<7pEHU)qpyfEv(2L>sPW3#A=n4TL*iNzW0SK_HkO5R7YaME9|kL75~(qk^QMggx>!6G9?tS9F36oD2z2"
    b"$7M?cp&_UOBNk+9IZ;yLD<1GBI<;Oe!8xw*H9N<Ocdbsj(JCAzc1eQ7T#z8iKL!xwUMvBv8hEgdPB@{<YiIyoJeZ`iy?S$(8{J4W"
    b"ebI{Al~re)5Hm3SSKENxjXtk*(m#PRQ>&k4DidI2C+3C=1=Tu9tQ@b;rMD6-Hxom)3BZ$%$+ynC?Yqx<<D!KzNwg<|kl$-JK+<Sj"
    b"04i{Y3}$5aZXAIbb}#<mnd2=&&R<$%aH<SUv|-Pa(}1DrIAbdy40k<jy<<V<ruW~|5Pg$^;s61xHFQswxD}cV<m4hBjHxFJ4CZH$"
    b"+D(CM5oIz)ORw+OTxKuoS<mH7dY+Mlk^(Szeo_^Qy5bJBW4ds;vDSx$FgZnrn`2TEiK&+62&3~Nt~qj9wsP$katitVP@qHR&2Y;f"
    b"dcTpk`vK)^&t)4Kf7PIg3hi{5E;Z$L_G?t&aLnNGf*W$6A1r|%nM!gvI*q0aF=BfBSBW@6<)``*d7ab)JTzUg6om2*g}u8SL}fB{"
    b"_l}5sVM?-Hb<4wiyB?kn@GKXPLBugMV~w9?)GOiTEW5kyp0n(hKitMIW$R38v0*eZ$V9n=Yceh|(dzJ&NfpnSIP*Wssv2%k!K-UA"
    b"I4w+L67VqAy=^%T>v*9YUHqbCOCbOssk2k=QlJWLM^kIHnyQ;k%t$4SYndd$cloQl#cXfAk*|Sr#ms6VM#zo1ImczEtbJA!sucbo"
    b"`^w-kjmy1KY!1}~%M*D2lYFxrT69+?Z1y|03T`8~M@Uks`e{#c%q^E8iEXnQ+DP#(Kio5`%KjO1rIcK|RsT{>Yc73N{p1!m37j>o"
    b"n!x4F8NzV4M*2lv$;%nG*OgRpd!bO+%=u7ZP$c6iS#vpeB;SkSQ)lXHCrQK%Us7IDGEO;Wk30c0d<8{@B7RVvryRc-PI-s9b|}VL"
    b"x)h&NbdcDjR<?$R3Yemdjw5|0dL_5;XoM*}P$|3TpromA1g5YenbjsK?tK`O!O&QN_}VTu((GxBhR(E<YCD&gDUB|t(ojsMZJArF"
    b"4N!TSqQ}>eU=xta3{-{&__Ah{MF{UjlA%QI^!nAK4|lb5{l3<{Q<bEAF~5f<vxd1%rqpl=_Z5*Wo~c0ZPAJ_P><Vv>^K=1jDbMG)"
    b"2Oz*YrpUH)fT_HxYD9}<Ba3i|g?CdtM~{BBjDJPvK2a{V@GdT&u<Fc=cL)Q-M-e3=s{ev++HR~2xvPqs4_?gGsj!1n*hGd`2nDZk"
    b"XrV&^IKiMA?8uFFmf4O1NsgetO<BI^1V0q8M=!mLF???qmMwxQ!tW@MPB+o#JSrg(aIsWu1vf$^0_`H>eH=(+yW*y%14`$f0A`*D"
    b"U%4@(oRaFTDnTOU`hi@BN%df^-4tGMZsr^>2e>%JK+Ygj=gJh{G7*^4lFQrz3CD49Vqk)F-haoJ!ctB!3Xd>?fmEokI00`tX|GM3"
    b"#^!BLx@FS&&C$ST`Adid=G&`_GElu3s4lbUZmTZKK=rZ_AKvArJO4*ApT;z~snh(Xa{NcypZFZ!<oz)4bZiAd6hR1LE<lWepnwnz"
    b"j5Pl$;;%yKkF-DOI=mTqgcFQkC=PTAZ1SkhO<V_16&pIm-H3Q>n%^u(tR{B_!udYF)NE|&<wFR(K@eUBHFp5Z8OFlYYX;ZUx0NwQ"
    b"9_-jt)5q5X<#><NagXy__o9A-#X06{K^B6@5Tby~RiHXbnO@C+#S_E$yv@vq4S$MFk<8I&_oB7lY2V~E%AnHIuhAjkSWAka%&GmH"
    b"O4GY;58oUG5_4%va5^w^3pV8C8W{OA2q~101{2+wjz|kZD<6dZ@!a-BPr6ByJzk9dX7Ar0N96=({+dj{ATuz?jMqLb+(N#bPe){u"
    b"31+6`45C%?LXGbIC>7?WS(&|*kt)-czKVsA^eD2=aZz#ECcY9A5`x;BO>T#0(YrJuoG~tD^9lPGs5_dQOCa2`0t04B!z;mX4;7Gn"
    b"H&s_0vFQeHccXkRSkiCi8OG#(5PDWb5Vn7B$A7kN?`5RS5yrBggQ&_+|5eqF%Xw|)aF#d#0Qb%e#>p=6?mIH!L{A~Np1|yiFh|3D"
    b"nji@Ih59ch;6+HdcJC$dZn-2~)^`QhFIvs@e>Ca3Y#}qDf$5zlZysJ)3zMQgIJYH<!yr{jn@C_2CGmi7Z4ULWUUWalY<;>H{2CjF"
    b"?y<aVMCf{uL3&~vr^gMop+-wb<KBfyq($IaDDn;W!A|mDBjT{!)5U!Pvf6}+h&Upi2RxT@LnuWE7TOm<m0^`6<#XZi^Zl$F85RT~"
    b"#00%MzHp&f1EmrdpZ8+xg_o)qUXO7T<R8eF`HjrwGLXdM7nTEMpe&9bwJ?zNI*sc){jA-(#OpUNdcr+Z<O30>UD+_B_D_%NgA_AB"
    b"_FGJ;A@bXsEPRc2cT&p~zxq#vJg4m-X&fAU2Q|_c*NKWZ2a<_x0oB{g%FYD6d(gC;L=o4Gm`w$4<@GX)dZSky$lcBrOFAr+mmj7d"
    b"R$Ym2+2W8C-Cv|@Q=p9yU+`AAE*6I8?arC#+{)ErSuY%)=#}EzGzTg9Z(Rh8obwf`raZ^K27&P${*)@^P4T$w(w+!xHdYizETZ|8"
    b"uxR{HXf$xm;Tla3GAZa#V|vek<f2g=B^zDmsEblM6f{hrPt!YZ<*hi~FwP(wW<+=~-tA#KcsxLgEG{Q>h*}DHr~e}PK~{mv)Iem!"
    b"6RR@jpuqGl@;Gs9VTkm<j^1Vqm7`<r;zwGe%*MrX7VrjWg9>g#Ug4v+Z;zmGR%=pjl=0efCMZbFWG+=>{=%^N!q$~LO9HNC<XIM&"
    b"ykMwj;I(@+19L1K$kLiO-#eYjC}13u)S|?}H#;g9c1bc2sSSm9q?cPW6@s40D=I#fu2mDMDd1aa7i8Ba8;7SRbgr$QZKfC8Rq^*^"
    b"X_~S*O5-ec2f{Zy-Xv6Y8is-+Y2s~R_5#PJeX_n=ry4UkLFn&*G^@qRVuLqZfhI#=l~$OBtEFNdi;%gb3Ps*&54~zd6XA#}dy(tg"
    b"s}=C<!f{&E(TYG#Zc7NUPT{%6eC%S)j}k2N;*|mDB63=~5q{+8TS<iqU@IH16&PnkEBJ9^EMNtQ7>m-$F(JKJmO&N8azqz2f9%mu"
    b"p#n$8Zp0gfFenjlSm5v4i}<}Qk6u_(@Vhz}E2;2S?K+dO**b9=k($SKD{Eitcimc}rQSw?>?Fz~DzNGjr-27?-i7fsV8br&>%kbV"
    b"nk-`+YX$#Cy4c5A5z3__d>)~Zovw>O?r9+3NS9#g?4~-#2`{mrJQ3?P7ii>ZTO-?C=g4hP_=1s$B{m;>xsR)t|72Yj-0A~{6*;;!"
    b"oS!EoS1YM}!osDhEJddKR&=RM@XXG4mv3xC!Nx*HSqV$X5*h(e*jk$Lr5l<Uj<A$M$slS3M-*8}lR+E%8+3$6z7zF|oe!d6NQF3o"
    b"=*f-fQf%wLO7Sx$BpOXjI%sOZH0|jy>@*Ql^~G(VNzXB&oI0qu@5MoYJf^N3u)@cO)b3@U!2w|3czBMrNdymG4hk>nonoBeo5i<!"
    b"d=L&)PY=Fm&jUUqJ<ceAtn6)Ec(hYh6<NxfDK79-D9QES2rEXeTS+yP+g=$t_7r7_ND>I-10aEo^aH5C6BWg7TkFM;<WU%{08)jA"
    b"%|NW~DkOlN#-TCdc3%ZQoP1JT%`5tjF-uW}%+efZlxtCyUZZQzW|pm^>}yKHk+?CE51pw|(9qqC{8hdeD&aO<O@t2M_cQ$xDRS*H"
    b")fNDzl_TBS18l6<-ZfB^p%=E?>)>H-c=3{_p{IB4?ZE`yo2$V@oco5ZZ%F1<&ky+8eJB+vRFGIp(Br9?4oXb1@yqPW#0}@D9lwP9"
    b"lP**DuD2AA-E)<oxI1~Pgv5m)cC|yo14RyZAM|eRYG1z>we+F<g+4DqObC5eoXCnPid-dC`ddy7{jG}UJvxzpQjX-w+qeyC$W$Zk"
    b"6q9puwkvkkC7THD=}QrK=A?Xv>ts^6-R?17Dp}4)#_S}eOYUCn7*sSEioIICMDaN_!VQlS_CR1D{qJUAE>;TB#O(MxSj3*rG71Ml"
    b"rk@D0d0|2q>?N{|Ei8wKy2?Y2tm`qAI%kxZ3BTdnP1kc3Nkr%sw7SA#%wI=L5Gh-^>ee9!++c*qTbsrv-Bm+wF~PC=Z^V>Oe~~Hg"
    b"?%G$a?kQz9C>&G3D#*&@Td(+(tmsmzjO(f?FQ<~N;RQV`9K<Y%L*K%}a)%nKDoNk9<6?V6Gjj}Ep}o;3%|vg&>baSF2NyZGaDqE>"
    b"m<Zjx6&e>s-5MzK4_3=5vHzqz0rDTFrqcYPsJw87!BvmfaA1CuT}Z-0hf%k`&~-^JgU?{OR4!KzuknEB`KF`_p6>8ibi=U;p>4Pc"
    b"FO=<~TVRGrEc*3VmPFqq@odf$Y%_&$>rdo)!E)EHzviXnMEu$VzFN(16T^HPUYbeZje2#G{LoN^{59O*DPGL|2T}lodCVjZsT!WW"
    b"9VSo^dyREvpYd&MXC-c%>98EOhpZLkDX$fHqzHx=i9SWC#^I00YVfo@ctvOUcFrh<s>o>a*)QbPrJ+}sTx58%niCvU;W11Bnbl-z"
    b"ug4Q@Xc^<VjS08|n>b-M;3~FjIYrbt47fGJj8@%c6;VF4%J?!apv%Z>jQk5mq9#vwZh`pQZdUUc=Hvx3P0)nttY8(+Lhbc=qh||Q"
    b"RBvwPGSw#{^&XR(orawy+-qWXkUrMQtTqXk(jzKF&AE!5h|4%*v2$F0|GsdHD3YGz$K?!NhIscI#xcX<U%*=0186~A9^?^%(l+Sv"
    b"<8F{Qz2+%836dKihn}R_IRf}pKAVNVOL89(HVN9ng1cjRUxBe$hN9a821Ii~lw+~?1S>WUzq};?5BHdgNJjAsC1zk;vELv1f+03C"
    b"<Zwf7Vec3{=$#6U@mlsG;KGO(f^PT@*7(~Ta5Mhq*{yj`iNCMP@A>(N*!cF<Q}NMUP&xRPO2sTIUlVZ`nEMJ!5`+pF>@%S#r7;BP"
    b"!$pV;=^mH-rZnIjB%@JyTH)<5UQEC$8Ezq9wDCG;$I*mmQA7Vl*M(L7SgJqRO*Ij5f6;2Sq-+}Fz-5dsTze6m5KG493LBLAJ$&7P"
    b"K*bIOBY%yyHoyI6n;a5PcTZkcOjYoR058rQ6hkw?`eZ=_cs=XGU!zLzdQD~sNp8Nl&!P$Xy(SAF*_QJ8^fCO&ryi*-%m<iy6LFE1"
    b"+myN{5{EoU7e|qj6MnWWiKtnMGL$G+Ua;#NI;i`upAW>BgkayH3Br*4Hncyj0lS}AnNHZ%sJ)mDWR>NUzAhD+$?fvjRP@U`^<MV-"
    b"darf2uO8V`0})Prml#{~Aq5-2E?JcR<8)@@yi*#GrApasp{#5jnlA~(JKAQ%eY<(w1_0*Z9$Vadk1c`<7m@%~)k?G$BlqEXW8vuM"
    b"DKR=~V;4E@W}D(-@~~G8-32RPey^28I;nWelQ>LJjp;wZNMo<{6y0wVFxb`9QNmr^h=Z~7j(q{y<%2vxC><kcPdfyRNZD@3J#R|x"
    b"MZQTl#QP(P{Uq-X#AWO!SzwI}uL|I%pe>NXuJjxM*Uxg;eORB5ivNGj1VQs<cX%CB&f~=}`?AGO`$jLEN?%l&Rf^78*|#>Sct5#n"
    b"V1K<@p}P{MQw}mWYG)7g8k8%C%uYK(r)eZ1-UVYQxRA?yZ%TTLK+vg>+b|j;Um_#lKSRgMKTT`s>McEccUx9nV%h7o%0K<>>(2dM"
    b";8-eVw!<fmJ|-Dw^J1#VpGqgi5#OLKQ>M_2azsv&64T*ak-t1f`c7d-q|1%zz%NW3=AOi1{wd-J2Vg}rMX$)-4AIBppnirO?u7~;"
    b"U~XRfQR@6pijD537aZMB&#XI+J*XLm7bfMu#4?pnJooen9f=U*MDVIym(AVjt;<&9u8V0e_T_PBYV0Z|fPh6|Q<y2mw~AO(%!90k"
    b"tJfMI9W|@tUpp|QhVV34T)h{YP0Z7nWXdY{L0VORl`E9|t|n1#O7K#qVW-l5Czn(@p=|Q<nkw%}%ymvKB>zZ|u{i)ybZThf%$F`4"
    b"rM!#4l#+i$bSC)fsXVWL9pu)a@T*}cVg#Y+mAJH8?5Pz>3&(C-n58T9id?97duAy~<wQmHX#k7~N6%B`K#3nkG(*IN)s({GSvs*?"
    b"&*zv}Tzx5?MfsYszU(V4o~08cwu;<nffDc}YG$nB00+YeRBshkGpD(SPriFc<K>+M>h)XNa)$dhL|JO2NWj;EL2Li`e)^PkvooZK"
    b"HovEzkUEuELLmH^lT7^)HEd*!Fl;qF9tLvJZ(L1iRs-muPv4TlGW0;-a#qX}PGMYXJ@H7?Oh_&Xi=x>?ABV=x)m81fDH$avA&mf?"
    b"EbMDz2}@#=I8}0F_-yik9$Z(+gy9S<D*;qyF7Wn)M3loOo;3?d$rr#wZ4~41{0b$bQ9KQOIWv^t#n?;l7U(M*aJTgOr~BJLueFye"
    b"I;%V`Ylfq7#w-5)ikvY<>-k`1+f%xM6bnz6Ykgo0KzDP?yN_P!Xs6K|7qzb5y<uMyXc)F<0`hM)_ftO{f0?}<8=vZ<`AP1m(#aKb"
    b"Zx3trT6xqtIn2$TYpv#_lAAx5TNlst><0gp&+6F3xYDVQYqd@e>o<>bxm>NencaT>FzeKsx#y$V+ovz{X0G(@>c`dQZS#51Ilm}>"
    b"?wo&_efjodT)C({Uo|T~I+f<^OY!>KsCb>5J=m3_!$IZK;(Kj;(=6wnzKx-WM)TXrVP{-!oHsXz=k>`U_WNaApMAmq#<l+WW_410"
    b"yULkY&*lF4bNTa+a&0s}I;5d?DxW*h@95j}XMp*$tj}%1ZzytJ`*GOBvD9kMpF2n6E2?(_05Y~docD8ItXufj%;ieu%6W~)KYD^O"
    b"tDk1AcGawx&8GN$zH$1sy3_9*Il0-!sWqGB=Eb+#2;OgIpP$dKen3<8;*aZ1@dn_QjUZ6xO#<%u96GwfuLNLy*6CC#U&d7IIR}3L"
    b"cnKzdI?wdam4u<zz()B0iyyPMtCO3}{JDm80amCBlW<-uH?KD3+Qql4W^;V?<6>O982>o@asCX`R4@O4qK7b9`2I)dTkUgmjO{~%"
    b"Kdy549_s#}`ta)F2i2$k75M0Pef<3SipIlm60G$5ipGcdt8@S6Rnsi3PR>WQCiF>dKG!;%*_S!|d4jL!eQ3Cjv<7pIlmL_7IkJq4"
    b"iT(MhT&tYdZS#C$<;JzcFAmJ*`R7UvD3RK_daju?{@Sxi@QbfEUuOM_iSuRsxt5!Kv4B{{m0A<XtAChVpPbjO`sY7@)Q+6bwVU%F"
    b"FuPxzn_BZ3%2l9drB>gROIJMpquCc{1aJ|4>YL{>;b%-8tzg_aEQkLA&6(mmw7<@+fSjTI&Fr~MeT?g6q$zseIhtKftg8)-&m`il"
    b"k4>0hLhCso?}8qEKEEJZrZ!rgN-gmDjB_z`HkBroYYqT=6(F!N&hInAS;O}~u10_&od0LQnMt$-jl-XQ^IMtc`7_qXRaop({V~y0"
    b"t?A+vrnJd8oyqsqXpL~{;QTjf?6g=fh*v=WfYS?@=M}t%;g8_yaLoOGnfC`+^su%mKVJ~7f4+t`VNKoEF8Yi|q&I4d=*!7HoqXD0"
    b"{VSNSb6j&xhM(RyD_@$8&$N*1&(BvkNLE0$FjV3fHCPbM+5i`ZL|_TVopbu<{pJ{$LcMYW{BeZe75+J@H$UZ`%H^9{?e^y42fx3t"
    b"T9bCKg}5|3KPtHn;kt7Baq@iEsR2{!<;_OD+=hp@P;Sy@p44bho?&ePBbtocomveMV0`SBKXi~iLeY<t@1H)<QvW=??v-0Oe;+2#"
    b"t@<-Et#ZBAEeDC<%ZHD@j~ew#8-O0SKQ_kpEw0ygy>(lLA=l>TwQ;L6hQ8`8`}Yr(cE|o+Yc>F?<x3YjFx$0uuHJ<DwRWpfhl;g!"
    b"twrNAComPGHg(g&^);^Dwi=x>j2}h<>d_e9wQA#Xulen;f#YvYTDkA&f3>OIHkyYYTek|N_3`&}<tJ7L_{!W2e#W<L@3rK6w+;Be"
    b"Gj1P3h1>JmZAH|zaa`j4cf>i+8iK^{0S)Ky8{fC;x4q5;=>zw>TOzs+v{P>q(cyT1|0qeKUZHO-gso;nzqK~B^%-HPVSiTJ!nuM!"
    b"*cZ}z>qGtast#?}0H@IHM|_WCf`1Vy*gj&*#QOEd?fnJ7(xK|@L+=0f{;XNPhskQyzO@@j_3g<m*2DKV0Q7z9TN#NGpY_^S8&Lsm"
    b"mV2=7ZxN0L)<yWnFc!-u_!~{+<2e5I{W)}k^#xqeKaCb~VV%{+`Pw(6t8x2g{M^9zZSD(-*O=0AYGD51$szo~_NfbMXWVXmtke7f"
    b"9=UxW#d|Tn2GBX|9W~&;W$ObW@)jDuZJ%-b=K?06uiEWdy-jn~8Q;peI;3_Oz7~ClMGbBA7_Qp)vkBm@e%k{2x`$_2vDSfkg8u}5"
    b"0sr{DN%d>WCfoZUzMMC1Ki3*J-&^$?g8u@h>S8?3O%Qa%@FkMf00D+MI;>s1)W)#a!f;?I7=v!>?&Y#pzxj>@J^-k#m)}>b4;6&("
    b"ZuQ~j^XkLZEv>(gy$57Jt(Q;V0Qxzwk}Fs<-A4aA(9g^L<d$%UOA+S<LA(24TunY4w=Tx@{OqDxX?1`Xw5;!oi}HO7=J(?KqxHFQ"
    b"nQvqJ3*ZHS16*p7{s0}{%d^Fx2l%`AaM^Pf&$xc?O~CI3pz5Z5*IKu0Fn-`qEyOBJb#rpH0{#J=);|2+{r;hI>$H*ow7cbYy<V=h"
    b"?i#nV%K;$0_U-Hgk_CQ^`c(h+D)q`I&0<a>MLf>-kIO<8h?II$uMEdAQD8RbNne2!p63?x<qGKLbgo(1R5a}1d1=qbSbhu|z^hmP"
    b"5s<Di6B7BFV%^j$3JXE=#d!L%nBYxBbXy<Ynv0i^POR}{3V)=B1s=SO>7sKt|7x;;fu%=jtx!Pw*a26i(irO+EKSjVMJ#`kCliI+"
    b"1)I7=0r6L$L1D$|Clc9jwlz;G9iUGohSFmqkYWW*cN=ltpaOFs<`M7ud-aRfH8V>Laz%gfsX2Y2LnX3q&}lK{05Rm%#!C|liQAgz"
    b"7}1G&&9K77P45mGQv;T>?rqT64x!kMP=*Hh_Ghe1c4Yr$MKm>TIJ06+S}bO1j3*E?B4QVmTV&x~T1ifql5w{1JZP8-*~g%9dbC)Y"
    b"BMT2g`-#r+f6hzAJcg<M=NzWwKj#UxW2lj(oR1FXu}gAAwc*fl!Y86o89_|JZ~gUXgjYP;%b6iVBixIIy_7!C*CVb3*@-yS60UDt"
    b"fp5tz<_`eggVLXagQ6R`?ZF6ByCLd43n0CqRg~6VDBz;1@rh^>i{q_Mh18o;Djj@^UJ~4_y-8~}UGgGd9;M!#qz)<vqFwiSMLegD"
    b"<f@_@#5`-CdNs&P9$jzX^?`<gP7L26bf%sZKp~8jEe6g2`b*RBu4wfZri{n)&_D_506Mxz?2Q^kMQL8mL7Kzb*i||$E0Qx&DxEC2"
    b"PspPv!athgai|HUm$2;~&j+me+HdBkD~@52&gLGD3c<ug)Q<>mgZ2+fMM~p3I4B&Gj{sH=cQ;XqfgH-Hjj-#>2B#q@pg07cRAF=M"
    b"KpedjW5WsB$O#Hxh6WWjG*P7}AMo&m$qx*Nv$Kk;*6`LgT)`P=F70(19TGlxQTby`w-#mB^KD3vgULbVFnN+0yriN%ftdeQqxTy@"
    b"_TGN;c<K%#x;bRMRixxYgjrB}tjC}-DyWzyoL~!wTo1RTa*zzwkIbZt_)KDVh|ohoX!OB4ewZHx(&Bo9Lf1A#g1WH@wtFb*qIr$>"
    b"Cr+AS^>It~t{3it%$<4A4tUGqZ1o2m9z`O73|vmZ9s~Q=aA`a{uYQrYIl4wvy64QMeJGTn)R${?VPg&>I?>L)qR1@F7&$SQWX4lc"
    b"7C8)rLGH{M#~PZjBU<G7GBfAvRF+e&BJbrM^Vwoa?6}MI9F5|qns-5zd&R=l+mD#SWn~fg@N8jY9tplHqiORsZiq(!+&xPd`Aa#O"
    b"sl9ZulEH9pe*z8~OZF9Xqdyeh>aDAKtJ!Qd^}1qzOuF;^w-zbpBvRjz;`DF)?WO<t+rO>pbCl!Hp72foxk0~`Za_xISGDh?85;G8"
    b"-8vuJMx$=uoR6Q4*2KO&pL{mX>b7w{8KZ@2@EfYzEzr=fyXJ4$RlPF2njVAZ^5N!UbNJ=kLvB!Oztk?&(bQWP<+r7IZe2mOtlPRh"
    b"JF7dlXYJbk`1sSHxo}3#@h7vnxE-zFU+cDZGwmMcH?>c1Yx$b-@cZYFH7HlAgM!;WKAE4KKTKE8=AiazI#;^+ULIWhs9&9JzO=tx"
    b"c1F&~*et$0U(F|nrNx)>&3toMc>B=3xNP5#K0oKr=A*9pdGq$$MGJpFpPh~ECY76Dxi1$T0;w`uwU5WX(X=O*rPiuZ2QBk?JRE-O"
    b"UZ1@k9X7@{(>Z{7aRSgb2eamf=liSs?zvU(T{h}Y@9yaCzV^|+yV?Lq_1g2`w*2XGX2NLeA6geccip>IUFl|Q*Uq|w*1FUmEFPfA"
    b"-);Q&qB9$O?*a?y_aE**KTj?$zL$p=wWA-PG=FN0+oGH?zx-SopVezO^X~KJ+uNJ_*7*4IMYDTz@%HKMO6lg?bLq)>``bh9+W?fS"
    b")?NL1^bAc|_0jCQc09Ofe(21)w~f1_-hJ)i3g+s0aCImCy=bk^tn&O~az7Zn6blbyyU`e*cUtw^=X$Gmd8KqycgnLD>-XlBeY<%0"
    b"^#8K=Zq3RfZKB|P|B5wzQ&rn<m!Np+iN46>i~@pyLdT8@MFj;9Yk2_Oe}0}PQ5UYNue&E==3*wwsCr!q$#Xs?30gKy(yc^Hor^yu"
    b"gEP&ry>5x>m>)PB5S(dU4$htSB4P^by`x&Eyok29#8I2>`n>JU_B&{w-KdqUgScBmbE6h-5i%%TMH9pRF5Ox8ydd2)*_kI{)*@05"
    b"l2_8m-7nQVIjzDTIHs1|oSUI$Su7cXIm*J@E$0kXKdwYKl_YXoN#bodtD%u(YfE||kxdh+HRU3Nl$egh@D$yJT+>YB9IOozX5Pdl"
    b"K?=IG+)`16mOX21=Bm4hT{>zthXLq}njmvd<;0O~oQhiwO`+_qAqvdj+dzdZ_U78x!MWsjTkRyGWSpE)*dEV7aA}z&l3qAg;_G*="
    b"<%{IDmL=87gaQOLZzY3eLoyu4BL3=57qlJ)Iw8MJN6?uIE6x#zihVlFZ*-xKPtK({aszXvN=D*Xezw}U9YX<~?3|GyI+?ZYH)1kA"
    b"#EtS`XvQJjqzhXO3NpV*U$SyClo}e#-5>RAbpsG^sU2;5pOeecQ3$6pLHL>>3z_2)Ulu`NpJ~xH%)|5;lx;P+tuzt*rYuga^s5_u"
    b"9p}fOHEwhqx?Natog3ek)e_WtQYRZnSG4iLFA4fj5I0iz_F|5?<~djfHvyu9b31m+R6F^hw`|7atXQ?1yYX?5jF!>i0R9!K+-N@A"
    b"%eGiUlXgsvh@gYSx5zD0q>-%*5@V};g(SJn6iKz!f#Yn4#23%Oia!`IUzW<N5bQBfC6?Np%Hzl_t@fZ8Y$XVrg1=<nH8h+*=Yy8%"
    b"@x{c$b)aC;z;AiISmC!GRo{-cSVCA`$olP`OLmY`e;K#kZKU503Q47<WvX5p1}>QlUs9>Zw3>i&KfcpzDC#%RjUIq8@9uo;i%oax"
    b"4VwP=5Xx~8p{oweBElu{Brf5)H1U<q*D&zRDUxK!MXV6_Zq(3dvTbadv!*C#%fy))pk|or(+uxs9QSEfKpsi&#&h082LF)n3IoMZ"
    b"`L1wMfTRq<=WaAu_w|X}qBPvqb&~*tS+O8wH<rpmL>H5&Bl|bU+!LT|(*h00zNGhk3@|(qO%fHNLYrzc@z<sMyiS5}=@7{UvgE>4"
    b"NU*INv|?uH{X`7U=ceFm<zjty@1`<vhD-Nu1p~*}c80(aMrI<D)L94Da!)mR>h>DJK7sJ+AKFq37F+1US&~U$4tF{XeD{ZL_OfCY"
    b"?w#ID8=M?d6`AF@)_j}gjX|!-M?Wqmd4K{XzSh)lq6=JY5{GOJDw9YcBGJtZ(ywI5GFYfcp;oBpo5G=cT!0Jl&esuTJ-ny=B?-AZ"
    b"gb-7uR{_lc1cABURA^DnHwSBlNLElf;yqu3KwDFusLf*E?4<HE&)ZXfQ%3`!IIvf$&lZ_5Rr;x^q|1|9Tn0{Gy0sO^@hBK+$>-5@"
    b"rX-+dxroT}Xe;hI@n{$<^<vCXbaCl(;((z+ZJ@Ya+pfp7hCtnkOj%AZ##-J~J$fP{Ox<o*>x)^eXXJvexYA~e&sj1E_gGHo<$l&X"
    b"j8(T#j?v8w`9@bNPcfatb&%yR$zc9g3$RNTc*(RZC|(k<OU{o=EOyBQ^q9@-RP!cmUK)!yPhP^jK9I1(dD5(xjO%D<F@j6%xYOuD"
    b"j%NX6pNvc}PQ7h_z(6OOyxxuVX$<}pi)Jy)$reH;)@Q|1UWNQ}8!LF-OqS3>4Vt(XxNzgmZ>Tj(9o16=pSHqAn_l}wE>{ZCrsGyP"
    b"piyaRv<Z$r+gY=)CF0GNa~X?7v=ds0Z3S;^_^~%Q&6=4rzte_K!j`9zL#rMIBnWf4?Ta9D4JxG>Nyt_{$0X^;doWsYfS`b@jeHRk"
    b"qm*Q46&KfCTZHR&D<9H3lq#d@y6h5@#-gvd4SU&H7g7yP35NQhPV5xY@hn(c=|F|kB;%8?YLlHc9TYb&E!Tx!^m0Owdl|}(SiBr#"
    b"oVSMT+9sn<O)u{}(XCnO5Cx@B*G*Tvr*KKgKc_Bms^&U!;P!0oT!0@nVo@%Z5aVpkDC~O)W5UNdS=dU)(Fbm?8zkI1AQLk>gCC{+"
    b"3f@}*<<AZeDvwBI|F5WQGb%d{s-2!r!de3^JrHO&EiA3$$Xli9lZ0R9#BFPGJDw6UtJlyp95U>B(N_qyr?gOLvN0Fn-4I5{kg6Kg"
    b"En7{wxo%5>qRkh5mMolPVVzs~KDn*6el*@gWxO3-*M-FtU?zj2`(|lSD`!9*SBz&6X(fIWQ#y?XN@`MQ0?KW7As$X%x!vko5H^?#"
    b"S_P<n#sxwW9k={+oD3FwLdITNs8YF%seKY8z8k;Q(EatEMB~<A-}mCCx#p7jy|W8R6Y9q8y*JMa5YVtYliTaI)@vCVaJ4RV?VK#F"
    b"E#JZpz)OYol)0v^$k*^|Lvujg59_)iV_glxewS18y$m3E!I~mh!6c>$Z|uohwfkY~Mo%p};bt0H?d+^Mx~&_!au2&w5XSVF=#n#t"
    b"Y1W+aT5r5LL46mj-f98sJd}dZm=cb0#Sb7s(#1GGCA2}g*4REf65o$W)?Bo-j;_k>@tsg8FWUVU?TvR)B1PNnxP1iB{AWz;b0P6U"
    b"HNS>t-P6@LY)0F}o<#*+QINHL4yCjN7Zt!|$yn_`O<gAAnG0N&P_YaXRy;LPfP`1aH|&c#U@nQYp@ZGn%$7I&uA!NOY-zYo#^;Sx"
    b"a=uLZAy28Pr44bpxwnQ{vUaz{SPdMfTS$hs4i77OR>!0t<&?CBK@u&uhq1PFCd<u0(73SQXdf&M^4PZC;x?e7@R!FZwZT&4t$1Br"
    b"WZsq>cg*Up0NMpG=9bjR_Xpu?--ALH%%)AYJu%DXmJ22OAcb@)j5Vd0xI*t!L*pmXSG~W<%H@nWhDNw}PgT>T<-v>FF|mqu)@*aL"
    b"?sV!Y8<VcX#yuK9IU%eRfmoVV*lmboR2IBj^Zuo?<I>j<Q=>o>70UIxLA!~f=%>lVIq;HPIyq78MVy9Gnfp>!Ku6IT-};Go&ki~<"
    b"?@$4WhHRGe9Z`1nsj-+ab4bSNHVIVf_>rsoics20lkUYgZYCOu4CRo7&~!^pDE**=nvT&prJj}X1$4g$q%MYDPf^Ipp>7h$Ung<m"
    b"hP)JZEM7Sq>fX1dauG_Iu;81$)-ddk>k(QpOwRyn^L<DTnSJk^O=6uUcMAwVb!G~&b{5E*9}9uXWxhg>vY0yl<@T8a)vZ?Jupgd_"
    b"MZejBT07})XtM=eu6IN=>vb9_L<oWF;uiKnjfM(3nh{~F8i_fl9Rd6#)~Ev94dyb77Ks&XJN7gsbVIwUcxre%D0v`~horc2Q@CCu"
    b"fNC9{clFTO8}B;_0ThACTy%$JJGr@~_GLjXDrVfQ5f*LQyf-0Av?b^=`dP>lxRJSjIWVS*c@cx$8)bRu-@C>%Fq@ko_3BGQr#$kx"
    b"K1{XNH<&s*WTD*ZL~>xA;&utWq%(o6iA@D*+^rCTymcodl`k^=p6fa(LSf_Ds;&6mR?%mlayIeevojVt{kjQsp{|0m!Xsp=QGYHu"
    b"nIoAc$X4T6xRhFU0EUZRFMTaqo}XG!;OcjUk4d>`-19snw@~l~>u^l{v2l)gCG6i7Vj9w$rTIHDvV&70Zk!&(vVvSn74kBu+v(Xs"
    b";7G>S#byI~_Lb?KFQ2NrvXZlXgkJPhRgbZf-pyHu(1C)j)O~O~Pi0p>k<WU!CdEiCb&sZk-4fWoOi!b0Uu+6i3Ei>*#SrOJ7phU}"
    b"c-Q{0*{zPV`O53K-Q-CI{>R{nitD~v8g-nMOq<15Gjiq0f_xsFw&LhSKk3xnbU~nC#1%;BQJclRsk8IoSDaKRDmxFyz2<b2x`uqn"
    b"MA5BCucN7`aY{sWZ(617;(D5>Sb{;aR-h0A1=e?6SEkSyrt)M&65sz!B_8G(?zl7+nH2mO+_d8~>DI+@X;_6J*L9PL7BUD{pOR?W"
    b"oW*_#pi~Bmno33r^(HRl)LSX8$19&+LvkGls!^ya1VzsJz9J5@cEb5SVe@Tj36^5KuXWNnku<OG(Ypgwt|WKkkg(sJ5eViA!S0KJ"
    b"EXch(!v?Wo?8Z5S(RA$)7Laao8%P?sPS%Ebj->NS&ufcdIdyIh8N{dnI|31?#0U(DxWpQ`-zc_Ur0;Q}+kxQEL5kCTjXJA)dUgSY"
    b"*OFRllVTSq%Px>m$fD`=9Wix_g{l|YTPIC5I`^km)UmatAZ`i76utCHLOvBny)%O1YE}{{Yo0PnvAdHCD665ph19;4$1*t-YD(-}"
    b"i~KoteK6ZI*^;$fuLXKMajfK1xqB_qhepnEhHND%!Ih-V$T3dBXR2fa5R6Ax#N2sP!)=-NfZmTtTH28ONh4?dPYe1Zqj02h8-s;T"
    b">S)G?JWKuf&g-F=367korUccb73qO8_WfHaeTmkIq*kavlkOL!kojydl~LUe882-Cj|UEEa`&taMh=z-^+RBGtf20m1S0g>9|H)7"
    b"46<Iv`!cI=959Oskp$1CXkj<}28;AbdA1>vcc;$8MQ*H5zZ3#Z&*omLd-I|1Ze=J-M1S(;H=nkY60%LsXlcu>JP64Z`W5OBJA>*{"
    b"lD^167;$9e_ecgtU82zjTlpG0rg!m{u|Lileoz@R1nW{!hMw&$7k<6>l>Mn|3uDE_?#m_iCrqI}v4OipI>`5=A25F~Nq4Yu{oVm}"
    b"1m`W!W`3l3cIq;h%sQ0-{X}%LUJCQ-e&Z3teh36SAu_u|1zk^EbDfNvam|jdWDRJ>AsU=fkP$I@p2`Htdn%G<%E<L4>wslCO)*!Q"
    b"xx8DNE{r(>&32z&6!*?6*TZy6n=)B=d4^mhB&4oBR-lghEOcKUos6XkwFAkf9vu)>3ZaE?Ep9-XAjnw*1ntufTRuu_XiTu6u^$+w"
    b"WB6Gv-CXcuxtJvq8nrW2E}q;03sR&~ZD%<VgE8hOm6F55f1HJ*pM>3=<XTZRm<0WeLNiiBV-#dXKTV|%EmCv{30rv*P3_=_*5<&B"
    b"dP}e9f(uH9rp7r$yphpR_p&}Aik$e4cLaM*`hFYwBP}JqXStxf<C|`lV9eu_ekm-jkz`XS8+{oB!Mi02qM^`+J%>^aWbLRdhJmGV"
    b"Waf?!D1}+a+8c6`OPhxj9ErKO!C!ZBeQ5}@Ts^fN>ZxtmxUdv994f>Q+3{YJj!zy-T^@v8nZAyT<1a|~Sw>hs`e|t}MR$~IUv8Xz"
    b"SKbxFPnm%hM<Rf}U^1Z2qyl+@EU7k*73z5nH5q>aDNt@~9Nnm{CxKe`8_a%^Ocy}SXD++ONqlm*DH25;9V+g!Vn#@^U?7hbH@npN"
    b"&YoZ0)qgj8j=B-cj>AWyCjQ)`F;N&OvJiVs>3XPgy|-LD<8Oh{>*4+oB+P#vuSe*nc-<%OGJOeBZLI%OK_W;Lq~2ImWytugJgK4S"
    b"lg8?B@F(ujAW2qn@ubE?RC*)!UF{e_a}H(5t{@9p7rJ}ifL3cTm&zM-Z-)t@#<6nit)Mdy6$&+V-2^U^dkKC17CYkGs%aK8o_tv|"
    b"9!kFD(igGulgdyr`B?zzfMeyy+@w&2QY<r;5MrsRT9vUY%EoI%C9QN+*9}uYy>eZHfTf5yP7XAcorS2MAaPIe9-4c0BYWmL(sElR"
    b"2?fiFh|toV$W16WI3nf>!EyxhiQz+S3g>HR0_X`{N5;xTCQ_huAjP|`Lrj0Bj6+tTh^}Ek9`I8VxA=sgLaT*UrI;p@PZ`S*G>?Wi"
    b"mE1WiPZDa$FmEQm)dJ|%lQfz71L*r%RxF4+utF>7U~*U!`4B1=j1@Ls5jg}>0v|#84xOtsMikW;^qK*RfQ8+9=p@jcMI4~0PU&RI"
    b"BZ?G321Gf8s)8uk*oRgSQ8*5T#9SbXPef6T6B;5HenwoD;_4APagmGaR6_hSqHyt!;Q~>}9TXglnc$c}CNi}b!PCExTM4Sq0pxz3"
    b"V%6y|=U~U{G0o8ir&d+Lr)rJ`E44dVr$M&{7R1VLR^SefxWe0Cn9S&7D0ZvzUVp?u=_-tx0yqOZe>(grru7<h-T3xm@#WnOaXmN~"
    b"gt;D6IxHGcu*?Q+4tUw6CudV^KIOHy@|H8`aTAX|EzzCy>e;j5siNyZyXwgkSBH)|BNpE1T`u;II*hvVvedve+tesP2abG~EPp_7"
    b"#TTE!nRsb`?U8=mCZC^>L{7`H1Nlnw@AU#ok8x>RDtqg4<FAfA)pQ2MuwC{unhEQ+)f#WpLL9i_9CAMgWqs?A4B|ams!ih0mew@i"
    b"C)|ABcWte__Pu2<9;@-naEqXBX`yg!K^9cVeA7Pn9T`E7?>3(n#GtQ;E7S1;V%5}yHcr~^8eSI?yK?0?e&ffMyBe2yQwUsVYRPSg"
    b"27_HQE7o<Pku5G!kMbz8l{DZL_wzHDPa%AUv*Usni8su(uz(WS4)$U)^-^v*`aG^or<La}>ad!ZOfE{E2{UCgZnbq+-rU5`x_eUJ"
    b"S8tnzirKFZF$wcY*Rb-`c~qnR3{oCc>A3L7TBZer)8-c|l9t58<j_4}eFjYjc5RKXV^p%*ny<&S2oDk04K3L!<VJywUt^0aQfhks"
    b"l-zy@{<6-Rce5=JqSEGc(F*%sDlF!w`veLQQynCvTO4+y)S1u{bb`sH3(d-V_9RpoYZmnV*jsJ~4d{?9-hxVJAjCwCZLj0_BGkn*"
    b"LUpYba^3)fzZkE)PUu&yR7V}{aGvj10jGgnsc+d63evD_a};C`MUWPhSjeuiGhTNvITXto9G_Jk030`)tJ?8B9{2J1u(^a9Jjd1a"
    b"k`o&FdxWM1@zQCmjWG*~&G?Wl4Je{Cp)=Yy4>_xe>8*#A%axxSN*wMDY-9C`lqkdUJsfLgAsU;Gwq-hVP-kL&5wc~0ccYp~Gc0h5"
    b"OH|D5yZ{!~>2b1wu`a<T1dosTQ`P6t3zQjyDTY%W!Y09SZvZhaB#mAJDqX55Z?%AQy&o-}cVyRHHH*c-N+Y0_PQR{#(HK4~&C1$A"
    b"KwPv$Y0O2Y42^IH=S%&PZk+wG>3Sl?np^78#BL^SVV&2|40J^?5tP~-qtQ|+V4&_$*xD5e8w9~X-uo@q2_RSZs(W)7SN&VnC=%}&"
    b"sjNYiTY^=u1&)Iy-cwVT&@;NTb$Gf%zpsaAl+Dz@ZtNtLQ4G;xBDcyt1;4tsK^G}O<3*IxwO!yc>ym@on+yslL!h}l6w=!rkHc8Y"
    b"i36Q)tm=muT2kU<-ozOhGVuep(6a4cS*xU@YuZhj>CmfmRgM&8u$USV2Ti*WYw=_uo_LQZo6%boI6>W|E7grGV()3u&M`8(d@fQ>"
    b"m1H5(h%gRlLAUA37dOs&yX&tTA_gQUC@su0YO|eWbA?{)X?`uJyD*3jd8+O=GFCEpcQsJ%i-9XcaddFVb9qRqFAtdx!R4W(-Agv<"
    b"s+nw?Hrpj+I;xmJ8G^<S1u#@Z(zS0i-qxX8zS5vre>I*RbwWU`>kfGsCxuIJu`5QSh5{FiwPY4`6~yNC?gtT?$5;?pBHyDx7evIW"
    b"wO(~f4T}}9SWTXWirdJuurb7??{JWa?Wm=Tm>l-4@!(uSDucj88^(4+;)x}IplK<Q?o7s8MUb)M0=H+4<s3H!)VXQInocbRBFXma"
    b">J|6-290w9d8|EX9z;~DsE+&RLRh+zDW{1Z(a}nSgdRGDodZa3Id;aY=n@viHws+9tf6V&>`P}%c(-L8)8aF9S}kcDp0`wwhrU0*"
    b")7TMbcx#nga<UL;L<07bNjF~&$U(E)X`z#yY<kQ4y6=R8V`OY4Xe?zxf4hsD7EmndUb2ZB(y{NA)xEJ?8AK<>oqm(r(xsX72Ho%5"
    b";I2I@!SW_aES^ztMk<ATrr|f_FE1)%vNOkZ-GDL1&#6N{=<GUM38{;2)l|W5&J%7WlW4Cc-8Itzw8e}B0Le&$GG*dEZm}Nh*oMx6"
    b"ZKA26**~_4n1!bhjq`QfiP8oGz|P=kst$?LC^c30uvgrLrSgt(#F&?^@~bnV{WBMjanB&VId{4SzrrNJt)?<`<n<M(uecQ!qL(I%"
    b"&u|L4{WLd9e|is^zIbY`_hgf6Cw>u-U7kZCR=VDJ)+vmuV^D!Q5TQ%5|4CAM_+lj0(7aKn&=xL;7}Z`5k7h(=s1NfYqIS=|_$o&@"
    b"QY^>2rW9)_L=CkR4uBG}sj${IJ7tIS-eTH(RQk_Lr6OMCd(vOddJSbKOk>t{(ZdBwzS!(8`c|>RoAwKBlbV_WWl7p!4Z~@KqyiUL"
    b"w*JgW*65|ac#owZx4sI~MH&@8+rzYhm{u0|<F)&#K0(mK{TqZuzdjEjASTFA&0{QlL7>wC$<$AeCNn`uqIySwQ-zQThOcuqH_U13"
    b"Xlcp>Fmn}<d09uL(0vMim4AlhpOBKjmFiQ){j#UWgg&T?)NPGAQ=LdI2NjFIx}`hoI4GiJBpfukSZeLjC)>G|mZbuvp@f?PG&vj6"
    b"-sfy9TgN&#-?Ch)vL8<zOQD5`ml~ox71IWE&_bbg^&!b)+3i4e>H2dob*A=hG1&Sf6u))T`{qWX%Nm-QJUg~JskE2Z^eo`U))i2-"
    b"zLjw^$DJw`50y*HoDGTtTWvQ^j(XE^<te1Dn(qh~PWzW?6PZs0^>kdt4rF7@Pc<}N>=1A<-2JfO@5T0L#Qh>8H+N{rKIRcc0asnf"
    b"<XlQ}x%7#&#0T)Yxd&MiYiUkV$B<t@7jBZRCN9(vq#xl+!RrQ{I%Hn#{i)nuv?O+qnQjMtUmPEN>OyS{*^#$=MYT9+rKDkyAu2o1"
    b"@&0Dl>jpheay-|NAbZ|B;Goo*EKw@BWKq}6Z6q2e$chH5rE%4QcBal}YUevFGiK9#7eiQ0-Iyl*)vnjFqk&U+v=7xY6iMXE)}X_d"
    b"_(@C&AH#Wb+Hq1WW8R9}LYCZOeGSWIPIu^<GmSWw)@gLMs_m<D@GCw<5NoZsGu@68A&8(Xh!k|!m$3ZGsmiXK;dLooCpUZ<ud4@}"
    b"If7X30Yuz!bct`o%nW!ALCo3&ydB!ud)n|tcKo)!7{^$0-B=9EJ@h?*f`jhuFrHCBL9clIU+jVEG3wGrg9+k<TirhAP=?1E+1bXi"
    b"z#CZDSvPUDa4?@Pju8}H$4j5h?@p&|=Snh|<-JS3N%(Nr0}CaW!JBU8^O-Jm+o)EUs`NH?#6v#WTw<bkZja;B9F9-Vg>;NUAZgXz"
    b"ZoiP~sl-ob7roPZ%nR`P*>hff<rXeUM%d=UB@SF7sBLn|bJDk!UI!Y*RezhPD4-Qb5`Hfi@&0-@HKBkAejp8q;QwBMd%XJO*Lu8U"
    b"`#csHis>lUXo3w(?2OObCF|1r(1nMw;rNlRN?%Sn`KliuI{rc@roSQiGFGLYt;XY+z<28VZ+GukjbhY+x*M8AS~v}k7UB4~l3Zuq"
    b"7ok2snT<t~$F2)WA2M=-9~;{E7>7>Bg7Q;k1)Y7Ct|z+@K?n-m$O_V;YF6vrMo+r#h%r<BskdCm<6e(kcY2_Vpol&V8?!?WrsDM+"
    b"I6ltOsgdMMz7hJk4<5SpwUAV#1caM$bk#^^jgUXs_J|HheXXvLrX}Z2Rr<a1VfT9CHES9Q<3@zeAA?&H5>bcKz=R-ZO|@3}*Z~+h"
    b"RGb_{m+ia|wB7-`dMJU8O1)|di))+e0i4p>(iaE>g3>{5h+(#B8-+tK4t61$3#~2R+*vZj!K*-<B}idCpnJAx)3+PWwb{l!bQx{x"
    b"6SrY#VZ*E67$9mhX*Rmuv}I_!u-_<lO<=q$xi^Q7Poi>vZf=6aGX=qRZupo(uibxaVAIDj<36tz1PXF#6jEn#E#zi>yZuw9>%k_!"
    b"-pm~(piZqJ5-iA;Ji8wkI|uDjU(WDnhh9M)rJ>~WX`r}ATPb4`x{ukuSCB$Uz-jvAtp>a_oN+V!ERvC~EgFmqK?t?}rAfApIKaJd"
    b"2GO?LVqNsQ<l0Mj&D>vZyO(uq0WI}_?U<!oDG5m;m<sNYjiDu{*G2Pf&B4T*P*9&sTP0aEB7ADyFx8mY_w*DIwr|(K9Tk0Vc@3#7"
    b"_%JrbjEMJTjC<ltsAR`&FrRyXd)}J!8yVRev=H?qGib)x$ONohEbOh+oHc~@U23ZMLJBa4LxW3hD}}JF^u<;m%AlJ?S#84;*)m56"
    b"ncJc!xHfQsPrLMi6xDoN<Mt*V<%t*;TPPQ84ZDuv6*tTJl<4LjjBTr5WZ=qy9Ja#e@+E_lNys^hshhcj%k4(9pY%gUs`0p95H|IF"
    b"B2CfU5ZsqbWOj!NsFwOf#T7_3D<*`dcq3=-ks~2tOS;n(YQk&RBL$&hqbJeP@($N~$|eNkw<PXvs>=jO0bSL@GVbFwu)Pu`Ba<oA"
    b"fKyQ8C+CP#32GENy4qxq2ep_nXN{$X`*yWv*Xsx|0W(-P*-k#-iZ%ywu_$QE`Wz(5TLF+P20)caj^jJUP3oTnWi5fgwhnG(Je!bs"
    b"7Ao#W<{XNky2;I^NE*ehk>BStcHU?TaxqUJLCx!%ITPI*B(a>_LJb6_xdpShe%Mdc3Y5MzEE%XK>%kWU7@4qf)_`tshg?B<dI8;b"
    b"zHokv7VdUW!WDLybrWD4m#yvQE7XCjfbMLPC&%q(7!E-IgsQe&CI=KKfuN`|<85BNyohOr+fpY?w_Ya+!MLZbMuck<P!fImb=_pR"
    b"*s?R7bFyit1T6}vWPSrBzC6*hCX7|vq$LPw;1F2|WiZzHARS7EAd^!u@g2!j^8^GuSQ5|-ST!~{>v|2iF&CdGOWFXcFGnWZtQkVf"
    b"Y|9i}tW(4Z3P41)H+CpsCls7Ypf`5jSu~|}r-S44+E<zopk~v?`>q$ADBJnSKUr<?6T=P++<qF)W+!2q6Wz`!+ga`traQyLcWXc^"
    b"4dJu!Tx`o^0&2IKd~$P8x2g-3EVSw5EI9S-383XtkG(+=%VAlWL4Vw5E}7f{N~o=XXKzO)djGa0HoIdh83$k%>O~Skm%(<%hRjU*"
    b"psPMOgW<g0?}i|cTjLc%^zF!Ipxnya>DEnrHMuP@8tjN8qb}I;db2S;46X&Dg85!a*jfa+)3M7?^+I!>fN|GXP?Tnaa6a1o=}E-{"
    b"wW>fq8C@Qz!EXvj+T#mt$Sr!HRvBu7^H)|(SNPDB4CjH%_caF>%7YG*^{5S?We^zT4ZNKMvT8M)c9TQ3>tT_oA_c#=(JeTz4rZeP"
    b">O+AK3^=$)bkuGh?FmU#k4tnK@^AN4#Vy1vS@eX&fS5L+P{FDPG-f~rSrWN8fyLr#RU^3#DGALT-szyn06@ng_?1d;RXEL>>rJy`"
    b"&#>a*i?{u}A>Z5Ss_oFt&>J*HjjRJM7me9e3If7M9BIld2#pm22{bIk%pp>5hhP?RGuC9=G-)$LGfIGKG@~GO<a$gC!T|3=t_P_Z"
    b"P&gGhI2PA~l{uwrcBw2BI;1Ic??CF)k~IfZ??FH>s-cC(R0v9e{4-sW(;aF8u%{ZDGd_I@evS7|-!FymXN-ATq}xs6+ga1sfNPOD"
    b"UGOU`J2qv-6@?h+J6Ur$t8^nX(z1bGuhYoX6lwWLRi&Uw$8kG_ApeS4(61tum=&|;6a&wMx*KocV%8+k6{7J%>N~;pgRcyXTgy4H"
    b"SpCg!Ox#Ni#wtL<O<+F8B!xw0*@L7@vtmwY3nMY^`z2afZdw3J<ul?%Nk}o!3_>%<7bzKijER9mHfAOO>Uyv_%cO%Z`mrsQu2^cT"
    b"Cup!Zyqn@=uLLb%QlRTEFpC7aOb8qIAu=;Fq0L)X1k6m{?>}sZqnE`DX_GuG1_KZFOarvALN1|<aG^Y}az7Nms~H&Y1a*mi!kppw"
    b"2ux>m>GJK_9=lnzJ1xmLVT=O5@F1xB%y`#Xfsxq8#Y}JD#8AHpN{4|G@0LZ#NtkdL6BWX;=9$f}5;%Ltr-p{*^2wh94U2JlE{pn2"
    b"q9E%F_XsosM-=X0ZXAc@8z5~#iGzV>=q0HRfo4UCJr;#)QNIgGJ1#K`cZO79O^ghq@scST@8$<;lSS%>E{8O}F)5JSoWlGSg@jKb"
    b"TtkHfK4jKQbu26B#Q^~<T8?Vjd;&Ex3BkCD41q`;;G>bkBOESlFjm6OFA97o7Ft-9B$%0C(nu<cLsIIxA?7Y|wC$A4x@er`aombH"
    b"X`3XAuH2dJQSAd?#@$~S!!(C&-Y~W)!KcM$4mrG`@=-T!s1<M@echmMcPLcrcJBk_=H(gm6O^@s;SxwmW*m}IKqMbv>btVqf#UO8"
    b"C74BeiR;er_B4#YXaXu)`Gv@$0h9I03hCMai)##6>iS8_#ykiQ?`OIKsW?tez^+-3X$q0HPBQI+ZZ!PSxHOZtt|j#`3vL#sa)#(Y"
    b"0c<GD+k}j@Du%_x6sCKJmGdGK5VP2{YC=RPZ1qB{TN-9ba6pfgCK1Ym+T5|%{7EjphN~Z9C!nzPQWsE_-jvu7xv#>VE+g`2QZz6w"
    b"sVs1*Hl9^YjJVx4){S}_RVLa4G(OS@pccEzc&lgMPQ^OMG6ZUDkUgS?aH@}iwB|Ok)(umb%_^=K7f=!|TFnxlt$X7JpOXTC<(Rus"
    b"HzhC}cD6I@PfF~%Kp;@AYt5~#@LYwO>E<CYCeT7qnLr<0Gp>eqeO;i_6j%c%ln#PY@xDTC#t(tm$OSfp4b)W=capD9+o6upVeWz%"
    b"Bn9dY>Nr_&P{2@a4)LBUZuWSq(?m1r<CCu`UV6t%FM>0|NDDD4PVjy<1fup5Di&NOFDB-pkA8A|^h5ag1R-sZMCJXe#o;OkE#CZw"
    b")m@c0-;*X*G+@klCku^LMbslo*sb<-OW`03JQJH4zb?xXftHvECPYmgA32tp6m)y<LS0wC*(vxm6rfk2C?K-^1U2h|xUXdY*B_sA"
    b"5{FYJu1IGSzch8(P>4L3x`8qCv)m8lz{a;E)`cbqLaYvMOR1lj9v_WFavS>s@iill+h$@;=r!Ju8-s73NG9`Mz~#0j3MIZh4c|6P"
    b"Am%3cHaBP|oA|N^anIfRVck7F-trutPCPC$JjGI-z$vXw^+LkhIdS3(39u=jrvrDvgQwG#0pB8;8+-8?{lPMf>o?ShqZ6xu`BIFp"
    b"cVlBEk%>bgSji-UKZpv&vO`Q9k8ms&I6nQ=*u=3E;`Pbf(h%em)x>xAZQ)e$J{Ad%-5+CiUMXMW`H%Asj>l<M*A3LL5fJ~S0yD#M"
    b"4^vN3@feeI_cs1{e$2-4`+4F-PBnhZHz}N=js~aZDMyLsEaB1}juRZ)kwP44<Km;lGJ?V}U4cWA7#xydM0230fccgJnN)&w>`>8v"
    b"?{9oOrBD}TJB3phMW>*J2~6GK)GHgiFcvu<xRw+Uh?&AzGI7k|c~W|)JHL3Ge~jyB;FP9hkn1U&lDGh<qzX2OodCw40ifzasRN`;"
    b"0ks*xd`|(cL?Z-Hvps^wKt~TCV5vx9JkU{~o3|wGNPRp-^aQEE_lw9Ig72op@l6NN*&5EvIHnsIlNiq%I2PHsz_E>E2pTY7$MF=#"
    b"Z>xhil?r%jgHsJ0iw7K^a6Dq5j^od)G52~$Fd*osJJI-@HEgeEj5DsGdA;*^!!_<+_dMQljmQ(|I7{Lh8kIt5wn%)VWjH&htBZ$0"
    b"Nv>XI`NQdw@9|G({GNgST14naZ~Lq8Q|!>~=W2RjFEy3EuNzihx<m?8wa!kNURdCpGOXuoO0k^M$gG**ODjWqOURfQq4bW%Vbncd"
    b"imKx-s%=uNB%OP{l#;FqiD?|NcSI-ZC%!jxg0HM(JjoBvfD9>X)zR0{;G3W!tScQILz4=X9+3*tA_ek=M95Dm$(ASI>gWj>F)lt?"
    b"1PrO?5SvJhV@CRW6hIidlO%Uras_kiR4=T?z*})qDJ7A6gb2iN-nr1J2wBIx)ww{QK+@|4RQEs`7ap_!^*a~%uG%Cuw|?uL3ypCR"
    b"usI<$3gCifFD}@>`rA7{WLXC)Xz{J}twXMaEZyZCQ34ko)WtY?=YkO~$v0b~Ac5rhc3wp%sxFrazVBA33vGUY#7y;XE}pNxm1P?&"
    b"3b?=*4Oa$9%!GuAm*KmKr35X)gP{M-MP<)2K;TW!sG~t$c=7`@aIvBGCr-DCVi7R|z%MSuO6;j9N~T~jT~O0Wn0ew&FI~pBt)c?G"
    b"6B#<B-W2}eB9V2+G4Fb1&~hnOeu1~{67LgVPzzj`5ETIMI~NepMNz(4UL-t8|LLA<<iZN@BAdv2<U)1cxxjqtY(aq9w-%KFumCgV"
    b"7E=`z5V(_%G@qou88qX98IdKSTbiw>MM2wtATu(XqSI<I9TyN4#Fs8aQdAm)4+>B)@8QFg!1L6%&<TEV!i%8X1J=PDUb?6P3qh}C"
    b"y7=Y-LJ6o}=_?^&Weo9j$cCixQb6^ld-I3T9x;l0y-JzP9TFr94%g01nL@?30np-u3%z21joapy3ivwi**(TKk!fv8FEY-l-}Hjg"
    b"7bP5`V5*k@OW%GGaus^Iw(bl8XiW*#8=i&^+hb`eK@*S}Uh`W4U<NfbD-_5>76}IASrM=|`Pv1(;j0Pp;RhG&9}e8|_$|c+bLn|n"
    b"xwPcy%%$s_YZA!al|{)F7Z_>fP9==w@j`xRnu+qM;Jq9mlpI5%C3H!Xr!K-Loy?5l2l98_h#VOuWO|rQnd&%vOY#Z;t51u1{E7ko"
    b"(?W|vP%~y#Fy%rhm{IcJqQDyTsem^$EdD%n;Rr0!-XBq+L8wfWLg5b*<KhcqKtdWnxOnMeB|+VuJQ;g;&pnwjT}TPOyLtlzKDp3q"
    b"T=3RC`ql-VIWUugOEWHF$G{efjEk27lpjL-sS6h0m@Y8V66`@s@~M-cpb6{37^(5MF1)xEzwi^6BL=u%;)MXD&W$FEE&-lo1o_a#"
    b"w?(m6_*+}@&;<bI6A^WRL@y!XgJ$5M^K^!aS*C!v{wgbIx7U_ekpl5Z;Rtk=y#jn*x{z~$xDQV*B=UGCIqCw!YpnF2feDU*AVC2!"
    b">dO|yHgsEWy=U^|!elYBsy#{*BJ@g%ThClWkv_U4h|);xgisFD6aEDkRjR{W^)o_4uq~j;QE&~JNC)Ubsewz5#nZc=6k}l0(Ha>U"
    b")nT7dNZ30>DIVkoAv;LmEWEy>d04OW@(ZM7&W7TfU#N-m^oxf@>BhG+$OT4*+1+PKg=}4~p*7S6k5Pu^)Nn9_pYZ+Sl`gWEUzi@4"
    b"gPO0w92k^@#4+k(hXPZ5Imfsy77F$^OaVWu&f=kq1Xap2m=yf-p2*-AjtEd9XW|pMZUh3VxG07-T_6`vOT<Dzvxy6JU!uREski{{"
    b"Pu~`GsOf?w38+LXdT;|1>LO+ZgD#syzM!9xXLx-nfYwWn1ZyqSvF)FTC=CYU;z&fXUs;$azs^g-4Zh_@IxfMpQkx;A2W(na*w5$_"
    b"4LS)2$9o(PfAlvZho=fWW!_+_6ymspV@Q$-;T%k$_=<dy{rmW+(0e<$4$s1u%>I3RLg>wDS-w4~#1;>9@oD=H(DD;BwhHf{{n)KQ"
    b")1ROrt`-$Mnf?1GzrocQK~u!!PoQzBm(pz^fcyx?*cWK_gAlSbmJ%Ib>`uaOQt_qkP|MWst=S|+pp^Uo4L!>PwDc1+H8)NLTK@@J"
    b"e!@di>o>g~p!*E8=NweIV(D8T*GLUoqgGIaZDk#{2A8E~To-DY$6I4<DuZ;nE7yx@a3*4USx(CnRGehEi%#{$`<B8D6KXGR^faG#"
    b"zK9rPy2?)xzA^JJ#zeR+CzQv!1;)9-q64MNnS0gIsl?!p#~<gDg_>WYSrt(0`>Uo-5>+*H4&aLUEX@}hPNVXo)ydg>IZEf#GLJ-Z"
    b"fceLY6gQ8G8YvF$qO$S`G8It*&(GX?IT%2tF;;_ftht?W0;s%0Vjwk@H1qg|=(+q+Pr~0qKH3`moJ+g981SQwe=+xgzDl0+sQ{?i"
    b"&pFjMS-d`Y6WEeRTyzR&)<IW;Tf7_GfGck~wYJd=DmA%t)nSgVT4}rkDX0NAf?&SbM=1y^(=`gmm2-R(h|^N)8*Rf@a9XGVi;=kM"
    b"=K|=(RN<;X!#~#7ip1RV6DNRl{9NWk9o&S=h;c!KSas8->L($9f5QCfH*$Vi?i4TqCz((AG-~;H={J>Xnuk+2hjc(D(@ra#md8k>"
    b"he*>Chc~49^^vM@;e<+lX8v?fcUPuyD@m5S;5MIzNwiari^@;NKL2Q3l?r7zbB~K%T!C|#*=$xbmswg}cc9;T8x<E%hEWJqg$kws"
    b"h5@agEL+NPDOQ3B7zt4ajDD}HmHxmbPtjDlM-zGj-ErZ}0AbTfG;?pOX<pY2faV`^CBcj$wfXo)%5jjLbV(n0mF(5|%s2zuTQqsj"
    b"uk=ae@(Kb)4lkpPK$x*>)@jjp>x=ig%BJNJ>S9K(@!o0bl02ABnA+_(zd<vpR&)`y1b($c^hD;5af=7k)?p+fXTXg^>x=g&dtIcv"
    b"<xNOlt~QmKS<Gjk(wT8vwDkmh1gNLhqUGjbxG1E2DY5iN{9Uk%cfoxQC{P+UN&tMShUU$^<m4J`=zTTqY(YO4`{8mUFW`02KU*_q"
    b"f%=FKlW?bO=WXDAXB}|fL>x?YRoQ}$TakBQ<GRo^_qtS-6HWzzT%%on!fDI`^SDdCJw1gSlz3C+20FXL|Ao2rQ8%EM;0z&?gIEY*"
    b"*6(5@NABvD2I?MpVP%XnFzRXNzMO%zwGA$sI^U=#^aNoxV;ojOyR%?333&F~HX^mX8}+7sM<Pgq=hQd#K`C*wCL{sRzr~NpO1yrP"
    b"7X2~ML<uD9iAax&J@AI^3a3G^Z)3k5Y(`V$%E!h2`%=>}aMg7aZg@-pIS3(%+wLQV>1P(uC*%&s$)WexL0RHAsPF6jKV4t<n+a*X"
    b"gR-s*EjTYWq<kKKUJ5Dgw4CynZ<5Fp)ppS;`NdR7%-e&6_k8mMH22Rz`~MWQwfP1;5rrgfL6nB<S~r26!bJ`<=8LYG7dD<y@B?Mb"
    b"jJIaskMSm)T3;BY!&dSF4ad0oEMjRe*Z`__{+<ZRe34YA>b_7>9bR6(@FYbw;CvOWtMm1-l|m#rvACzvLmdrxGr{|=1-=K+WHm8_"
    b"({Z#5iMxlqQAKJG5(I=)@DqtGMBGhC<W3t?UvOD6OQigg1t#URc#LakmYDbD!7kd6L$o)O@q~1&-C194s>o>W@%Nz89r)KkhfW)l"
    b"^YBr21Y4OnL3kswaY8}jQD;~3QFUH>(@nsHMr5lKPK9TT${-v<dIL&TnM|jc4F_#(q33G;(4~BK+r|+KsY<{uR72DWGLB3@Z}Zu)"
    b"zSRocta3TXC!m9EIIZ$iHT7`O#Z$u0iTF!K77x~TT{!r1ia`NfT$frk_GZBet_Q&a3`~73;VpZjaqit4vy|!J0<z_oYV{*_UJF5|"
    b"GE_s!P%$(I1^F81QkYpcOLDlOL**dLATUAHo<jX5IbHCdda3RNI;y=3LBhemO)tAuy=Apt^RvHsoqvp75G*8%BWS3!wuerYpO!g<"
    b"(|W@`pPGp!9qt4dLiTLQI$5+SaK>HGqMl3OItU4ba>j)HS_>7y_%#sF1b-1v=dB;tzjtdkMB_8liJTrIC_SEDT)8fF!07KwHO0yj"
    b"Ey%<eh88#kp9weFKi$>;Na7d=Z+NrT!#L?#g8twZSbUzpub`q`fR9F4)jn`o+6zaeM0UL)K(OQ9mNt?*Yl*)>)z(BG<hGONdG4E("
    b"KzO0Td-@go4^&|BGG7m5k(%?&Dk0^?J2|PG0>XeO2%e9{ajLuE2qT_Kl`oQFv<<9@b^sHz<Uk48a+Em{+K>4P&L95h(k1<3`8>Ef"
    b"2xO`V4^X8kKaT|&9J`y`bDUqmYNswIC)L84Q<ySg1x}DHsV>F0$D-)lyDTv*$*v!4*rH|SkV>TZ-(Um)(=x%WeV!!M0=3>Y6Dq-Z"
    b"NK7;jAuBAW)q;ux*&>2$GUE99PCjgsye#m*7qL`4g6jQ=k5$uStV9x96H$yjgvtu^SXQJw#&=RVh?MblA?tEpe@+zz@)X*HaYYRj"
    b"oasfC{N>;!e<J1YI$>sUN@A=<He3VDp;*qGm&Mh6^7e?_BG+Kkt8{5Bb~*T!a?)XXtOZOW&Me@t283#M`xfz^ouRBuA%sLDZh8Na"
    b"nc1Z`jO2PUoeVTq&R4-KfyjQ>mF((P6|CvtR)?%eFa$)?0Yl;OmJHd$bFub-)?hg^p+(5=u_*lPHheW@W&d0qaPwC1kacNdF^1La"
    b"q7^}u_Y>$8`+iGlLFR@UZ?MB+T89R640?)N0TvJW5+lxTdB@-Adq>lsU^;}FubSpu@MrxVsFan)YW4)dKn6$<EPlpv)P`c<*+Q@%"
    b"Fsyz?5c=Wv@-muP^$i@)gw42WFVk4WMkV4#kf)+n%7Hgu7rQ>xh=YvfFa^rY2~S-agab{_;?a%ZB7m;AVMS_C{L~GcUbN#RP$EZ{"
    b"Q^%8w+lo9hubE)y4YkGzIq|b))l|z7zfg-L$gRlB%p~0BMffOFT{YN+nAb#FUqNwY-T>b)s#}~;PpC?UXdxop=LHo(m{~N_6D-o8"
    b">!@51dS7UrZ&1oWXk8wbs&Ijv2<f)N%1&lRigkMHHn4s(AQ~^ZdBugd0LtfDzKM6(c|%PIt(V^_phDuonA0okq1YI>1au3?5=`&_"
    b"8sK4Lx?k+xLg!-dyg)Ctyr@bM(ucBM0)c^_a0vtXG7HFI8oA;PPS7J--1d?4iqYM{hgO)ohVS==Fh<QMeYWsl8L#=c4?(VMHU1k^"
    b"$J)~4=w2<$KIi(Xa);XE5bynOGkN5%`n@5Mp3$?v^Ud3s`!VK!j9Y(ke#cTU1f6%kdEKDYkunS<7}S;IK^@hZnaH{SFq6kPmHiEX"
    b"R2Ak75D%@%giifjPoiC!M(;v{z;X$v<rTVhR)_0y>9`4{pjK$f;>71&sX7K0Htm3V2T&ASoyE>fg1viytXW-$MH-j`SlbpzoBpiN"
    b"Z%}$*=iN$Sngb<0kG_*&H$L*ME7Ta^qRH8pOH)@MBD9?|<dhV?E93To427DWNJVr?H>a8d6&S*(yJsF(H^DICf^mne4i9cbs;p){"
    b"{cciX<WeoKOI)YWs*)eei$`Fhkp^u6#<VFelaM-^XN(HKN1|yz@f6DLd_nQtg4zyOM@(N1$uyuFU(*>{%#e^ZQ=;fsJO-h4hcS=H"
    b"@pU?(&<98N=!Xf&FjcKheO&sASJkEa5GbqyO*Q{@z82%$?-(b6Y1G^2SR7Cfro7NFP>Si?=u}rB0celD2=@}fJZPmc0dNq2sw@c|"
    b"Boy7a2=FEq<hqUqJ@)nr;$Ed2wgd&$YAq=!m33jYI>Nni?1y_RfqU(M!wk!+UQu`@h4+fq!)3gxEB^_)vaE^};SDtC2h0Lv88$XK"
    b"x0<|2rAu6fy1hL=!s_c*=U$`wl>sa2zCj0SaEAa7LEi<T84q1S{tpHdmovP#aoZCA^=A#uPDQ?II7|;X&i^!Km%irn47463Z)2~1"
    b"zMgO1FRg(t(FIvri<n=qdpK+{p!yAL=AJzMW3e%l7^@>ZKd^(Jx1i{F0@IvKktS8l3eaX;c`$n{2b!)QRc53ZhRdbw?}^`0y=p#G"
    b"JnouZ&y}z9K4;a}xV@}2pz2(E{y=tFu7}>v@0b8anelGq%WUDyb2!EJ<lJ_Hf#K!O*Avw9dYJEzsw9A8EAY$u&CVIekKGECGm#a~"
    b"ot)6ZbSJPByv$dOv76;4fY&|V9l2~>lbM9RNuWeS(8HUBd*&F&dY|H*NrYEJv&HRo$oyzBhN&*j%nZCGhv1|v!=EC?gT`h;aQ_s1"
    b"x`zHZPe_j2@$h<49N|_<Jl024^11$ecYb>POgV5-3eR0*>|+=BL&_O0q<tnbCC~=I`K0<q?8<U#Kc)Sr&!2DI{=f41e*_KXs;yoX"
    b"S8M_4vEAq~A^9_!x6Ofbt)P$Fp2@!2`-WS|V&YJ4jmJ^2wz{kY?30)lxC6HT*knj}gQGvVk#Ut4A6NYb9XvqeD;of`n7lw+^W|f!"
    b"6Tu&eA)^}TP6hf2uK;*&+%VALJ7~%I2EBU+ZGVGq9p6C@zDZr|-*>=%gC_dgd4j&ZgQn%+3A!D<gElqp33~NT>f1uiH|WMYXeC9^"
    b"Ouzl3fE%5GjpI!NW1ch6sBWp)Gvg*6(exGWJ!SCF2<-0aeP7~`jQb=`0hI2(K=%xRQQa&Q20H%+{fVG4hKdX{=<Wr2v#PkR;MLI#"
    b"%NOX*@g4N_8+3-C4@4q#kDw*}8}x9+r0^uw`X;sh#KnW^aX}eq;TyE@5Xia`h*Tix0iGYDK&3v8n`}O9Fx@7PF~zYY{Lqb}3AjBQ"
    b"sR(iE@HM6}jzb))E?i1aI9}pdD`70kINspcK+t0NLN%m~H{FQr(i2V{At;I9_>N->K~+>s8iYgYHW?`p;|v^2IHnGcXE;{VCUapJ"
    b"r!cOgF=&&iu|QOP+|J!(RN@mBI3BWbf#U+l7LKLxpPsi76_mr|&2J>U+0RZ%j0z3MBG{259dJx>jCSRaK3?j*=2xI*I94YF1&ZS("
    b"jy0Sw)_YI(Q(1Tle{J3o<Am+8hB5BwfoOnZfq`bIYXaP0Qpj-Ug{8|+T@oC-I99~>{k$~BQz4#GZxme&$0?3UiBy}&6;rDrQWP+r"
    b"KjC>3$C8;mU7SoRzi|#^MZ-5Vw)olrtr-0(Z~*EYjaPqeaF!a(xY3nI6Q2nzdH%rsa9z2iPKG)Lrj7W7S4R^)L6ZzY4|V+knx6BD"
    b"O3>8=_mc|Wpv4DhusFkqg!~P9z+9Xq{;*yPu&wbg(Dw&u5uaFN0)2v3Z$SmxBu)JUY8GFh8y(?I3JHVvqxTdAd{}U$3J+AGgP_^K"
    b"E;gvE#S_(#fo6jd3E%d@pC6z>z?@sie-c_Hd;J?UX}*;m*6jtlFPm?m`!6X--Th0zjBAn<Kl2R)w9E1->lw<LiqaERGveL^qUq){"
    b"zw{sZB_#F%^VKOSUS`28?nm}yprzXj^zHZ#+SgxPNDqq>i8MjoWiQa<-8-q;MtaXT48-kGCTNA&$E>)0ftK=zKqR7yCWglsXxo02"
    b"9l#74^Kc_Q;R!(M51~m9(3fw}*8XX6I)avD2AXBr;RAG^^eI@JHF<%)Kgtdb$^`8_rggqSJ1;d#s79%HQEjR30>OQD4*_$Xr+^8E"
    b"0+w~>39tStrk6l8q#6<+dDPS<dv4_WBYlIu7!_y=Nns1uJ1@{;=K&A?nON^J%}F1{JQ;m1pDs8+S*tbBPpT8?fG!<>gYLhiAfpsS"
    b"@`P7MGip6R`-DT##y9Be!{Wdh`Urae4Z8UNt&kyFoOpPVYKjkdZ&BciphuGz=puRtU3|-0d<kTPfk-mHLEFn`_}n2p>-JYq!;~*I"
    b"QW@3Q`v%?kwm1fwdx0J|ewu~y(xp+wxF7kZvJn62g7o2nkeXQFNK)tNC*7CsJRL}rzCrh1x}&5r3;!=_==~#btchMMm{~kimAzR$"
    b">#(o%gl3^U{iItJy2Be0FKU5i;Xeb>=bvlnAsJ#*0T%KCeR;UxfqY`2YfN5L-=0(#q(G_<FDXdo%i<KwPhx$6_$3f?@)F1l1v0w5"
    b"K$qX)lcm1<H)!=6G;`@n!0dOjH^!T8q$FpXBq4u{zp3s$EzS{rq?+jAQy|$(z@q{qvzb2gk$rnv+(v(oY4oN(W!-=DE6qoY8-9bn"
    b"SD>Zl12mT=4*`!SFWp^Hz_R#)S3@(1-a&icpj+>tY4{C#^$uE{yg)Y|ksibG+qPjW;a;E(2AbY8VqtU_^>5JX%Pc6xVrug(g$HO_"
    b"kQkqH{M5sr+yLm^Lyanw6&BkOn>^G=HpW}{G#Ti}b0yhZ!frFrc-KQ>kMaEpO~v91^jLh4%mnx8R-pACpjEaRmw`S!K|emH^hYg#"
    b"pzR-^W$^{N#hzRI{siBkop;cG-a=gWo7!&T|8xs6-L0Rb%qR*dlci(?{gyCD3hOfN76VS|N^Dd6gX{msDu>D{oK5fqy+Kq46Cj8E"
    b"&jkA)oApBn9QScdun8do*4&dH{Y|auSYzdn8+9L*zk-$jc!TDlSLHZbp-AMqu*Q##pnviC|I*UX-)R0u^EaBm(fp0(Z!~|S`5VpO"
    b"X#Pg?H=4iE{Eg;sH2;4?^W4?{FTeeZIT-#C@Pj{Gc|0QFA9Q4k!^y|LKeqb+%9T6^pMQM(63_R`&2oNT{Q=|O7n}VraB$FHw^qG&"
    b"uP3xtLbu=M*UQ0j(P?#rF5j9D`ocmO%m=IfLJ)fKito33-MHNr7M(?}2VgqCJRd9oJlzV<?yy|_ah@;o)gO!e5NA(RJ)z(4cIKV_"
    b"Kxp;my>5$J#(aAo^XpYh5ZcSuV$kmM-LA0Y;`v%=!+&wNx0<*6oql@}FYBoK4^*rD<qu$K{*GzQ#mnAc(ChI6$MMT<ONi&ob-O<o"
    b"261b!SoVRG)?xuzdo5mQ3o+N3x7P6@?zQ{<7S~5izx~U<{L6B+{>TsW<sZ92_Qw@ue4KxsH}m}0uhsEz+MEwxw?DoPhx2d$#t8e@"
    b"fBjeSYXt)Sn13Xf)#?1P{yOYF&gtsof1J~=)#`tIWcx$0|1fm%e=b*Fo9k-%!3aP7<72<NuD(9*tFOcVJkFQD{|kfY!KGiT-F&m("
    b"?30h(Y6loUHm8r>{40ZNFMB|@L`i=vZXfRE6kqA(^gEKgS~eN3e|!MkJp*=550@lm<ScII)%@#ge*0L=;|yV+fSJ`tIzLq;077JR"
    b"a|bN({5X#{=iBce6OFVwT?TBkKd+K6IQnte=eLjJ*WtQ4eZ+^auhr>z*e_T6c=d5Ud>k%cA6M>oe(({et2jFz;6h;ba7H>9r1=H@"
    b"+MhQu1GZ-LZT6@0JkJ3+-JI8#eF>C(EsHsjxZZs2@Q>f0B4^)B(8u{X%{PmW&F*;kI)98|_yG+4fqzs)S0@(p)2b`5Q`MjBB>o9*"
    b"!)E_U!5__!U#=hzu(i!${|gQuHt`F)7*U_#>i=L+nm}c~+Rt}D?&0g>kAJ+z|M>U=nEUukpZ#AIBoH8o17RJ1UzMBF`Sj~=49pR)"
    b"WQeMnoAt+hfBW@u!EZ2FGQoo2UI+i}6?MMm8=#EYh%&$A=U;!(_wiwO%vWHqtMa`1+Rt+&tfr{{6O3<tIWgPYl%S2(Zn0XTZ6QBE"
    b"&hc_S{qh^b@jL~DGa_n~J*j<7K}ta$zdpqvn^cx0S^9%^h2K8@kAHtV`6i?Plp*;E|D6j)&$mT^5YH+4&|!Z-HXihY_iff2M*n|Q"
    b"@<o|%z>>><eEd3JE`ga-U6IR80xtd=!h<NZTYZ7!|CdCg`Tzsd;(svU|Lb+GCZX>OnB#uk-VfjhqaK=TWx>BMAZ)H;h`fI()Ca16"
    b"d^~J;_3z%-W%b(|&{Y|)j^~eGgL!^g$zNZGuYY_)-|Xk7c(eJP9sdno2d4j-sQ*GIEY^X*7#08a@ykc!CC}d~7Y3*=psW0}`fmsV"
    b"#D?Ph9rSzt^*8wX;{;&~t*FlrT7RDZ*L40cnTpcg1!DLD-D4h~A<7{@7CTQri2rBWVT56f{)1ih>t9OTo-nEY-w^5#V&@BVvx=nC"
    b"`RiB2`rBU!6eNX?g|z+ll+Opor>`pnehi(zpVB!*_-e}U>8h-Z{8u);`um-}|B|*UWkC2i?dIn={bzD}df)H!<8ifL{`$`y?jKCH"
    b"zg3r3S@z#60>+p8xY-}XvHz=mI>kKSf@JvXV<tNDe*zQqy+BWX((%nDL-G6KkygLy!YgV-{C<p)jsQG=B71)Xvgp}v?eu0hPgZ|y"
    b"_Ui*o``<6<znmaJ#;afc?So0~-EqgdWx-cV82&LPuBVgHFK=NK9ptaf`vpnVWN|pQb<2AL@~ER~`2T=Ru-lx04B%j5`~MepZ?@gY"
    b"kt7Pf=T}5YCo6zV5X44sQ9^x@Br+2vZUulTsVSZ~fk1!^C5V6`04}B0oVqXfT+P$W+&*WfpQcYg%v|+v<e$_R%qNU3?jG*3fJjMo"
    b"rw3I^0uk=!o4L7}xh;dko^yD1a?&4ZMd^&6yKt~OGhixaP}=T&Ga7UcN7z{g?p&O{?+yBI`n@Att4myzm^*G|&^>WpcZWT#5Fl~%"
    b"DBfzbsFfg=#zEdA0vdvlE{zHJ(FQ6I;W+Ht!}HqSgKa&hWv?Lgi37V~2ItwGZ<e4{1-!%!p-m3ADUk)LFwWS#N#HkQ&re1LiD(te"
    b"#4txkFID488{BICNy7sUxZZ$&?EJCeYh=jnpDOENxa(oKEfa>`W66s-b*J8N#=t1~6R7zH`tEDRepms$$6@EZo6dmpI14`l3K1h~"
    b"WfbA5jr`>*n)5~yTsbhs;cC8g{Dt>}L*&Mvl&FBdyTd5BhLdaNd>?oYuUf*Y4}9i%ff={lDNMPw2=C!vWLhNW;{z#k=hv{;5NM3V"
    b"ay3_+!r|ah@aesW#S9r(I3pr|i~2)+tn7fr{L%#ZT;OuY{uEor620@oKU)+3F7S9Odn7=_R<MNDKvckk8z~~Pgm{o_5xf0O|J<UP"
    b"qtnP5uclK!`ZXM};76G0HOX?px%#Db(*4GH^R@H(+fi@0jvd2^<xbM*@wD?Nu@$>hALd{dAi?3L)}EHUfv}TLA5*g9$noVYKCYht"
    b"2j^K%fpx<<L4<=<$6-mV0M;1997YI_M1wB`7M-0644Q~B3euk(Cy2UL#$t(4*b^R<90=CB%x;n^6asOOv{%;k`eKgr&1i;#`RqWf"
    b"$vp^fzLmfva8m>)IxKb__CRgA#ms$_!f;wfs_>F_NZpWZvv;tbuytZU@+CGl2Z<)|0M<301vF!>CFE)gNeB+@^lW5JS2KQ4l_>2k"
    b"RxpDb3FKk~g!LV)SdCWm5_OQ@#j9Hoq94t}m?j8G-}%MyIj|CN5;YsWlSA1*J9BVCVFaF>?w9g~PA6e1gNVo<cj?mhAAD~G*yNyG"
    b"60JN$o!F?e@U-IaLw`ryDO85N5);Xk<x(&7Iz%a>NkA_rvFNx$L@$o`#ix^ZTqtL{xOSbJ$!)NP{zo{qu(ZyfFS^GW7GaZ<z<*fy"
    b"-jam0l32k@HM>_<r(@OkclJoWRIhRF@QpanTKny`o#C2{8tJKG!0YRzXP#QTnCp5JZK;WrTkg_&s!wuZkqECuPi&GZVe)co;5L@E"
    b"au@LG>1r8rW9*qrJK^sg;_9(qxK(E*xj+U95%r#ZZf$LCfv`M5jZmX0xOdo?%iz|>cY@B`x*vRpUOHhsaVBuqmjpq%XSRxX_=nYk"
    b"R4yRa{`gZxO6>^1hizWE)5Pw3DOcQCf22+AoOFj@l~skAJN9QKI{T7Jc#fb72lzH>^FWZ-L_jXtM=Lz|QRT;jAwYH_*HFbv{1>MP"
    b"rLTLf)m2c6CM1-DFn++@F3~UOX6<2$A0(#MKUq-l)vI0nR(ojfCNO~2WFS#oufREfs|~=7V;|_>R-@M1vtD)Zt@X;nUx|!OO_uPD"
    b"XtDh2RYSBG*I&J=@1$F=H<Q-m*-W-B8W#}Zy9P&rL4b|50HaR>xbqai+1R-cqY1%8Wd<;X(<v}`otidLVix#Kb|SEzYO#^mVoe{y"
    b"IMbMpRJXSsvz?r^`0~pgY(1I!ypD)PYu3xE8x6f1_y1$Mk<7;v9UA*Tln6<qxKXh{2DvtR#QRyv|GZTyHq^2!SPg55O64!OleGl+"
    b"_rL>e3i5kA$ZPPwVsOM`cp>Tx=SzK$D%hV}LwGlFqlq=>4-dEATgMmum))bIJ}?UbNPi$L0|f<MJr1ttTkhohRSa~ossOB@S5b#|"
    b"`^(zH9&Gb3zpOXZ`x&y49eTZ0qQW%M$$KUqId3FMfd3PaGRr8RTMtd^Y<PssYh;1=U9lco)_MQTfi-!k*R0qB**-+^1{k$xvW;d1"
    b"ma&CYh#wg<)54ea+9dbo4!msojY%2XzF6dxXj2J~OB{i?lT)VNq(Uwf`rJD9r^~!DEh^KdGK1jyW~sVguVEJ(s{b@OySV(+=pq8q"
    b"D_q4SPy!W44Qf(uPnC=P88aSu<HTBFF{z^)kQY(y7R;|>3vVb8nXo7bTEstEgcUEX;cJ}*i17*~gasKM;;JxWMB#nhNo0PTUvEnk"
    b"vvht*0)O8<24TZ|_oel|f7Cm(&If0Qz2VTTXAQqSg*MMe{j<|y3Z{kUA~bk77+EQp*2OuzI6C|K)H>;%UYPHWdv8Y6&$sVJ*6`Tu"
    b"=iApq>lAwP7XC}Y?DmG%|FpATZP%=K|7gBD>Ybcf2OtVqZ@zwgb~Y04_>>n%8(wwbwvNl4PQ6XK7o1m`$1<=4rMSYc%jUa8!4JPG"
    b"OaEbMs`075Mo6Hb7tSi)jadvUmQ95yFbz-&q)XcZ1{UxGIXp|Sfj|w$GuQiIUC$mDHx}@LV?67}*IAYf(XS5Zhi8{}Q_gCb;h3pc"
    b"nic5ji)P~`^sX!r61O-=S0HBjQH->`R;|LnO~OsWTwk!BjaJjES^m<iJ~P?`!fr7ve~y=nFX@`q1+=~6%>ic%whepE)3+7Y#Umc4"
    b"oMy1RRWB<jc;z!)ZpFUffT4f|UE5DXY^5O9%c3(kKm>eRG3(Kv0clIu^yCzr=j>{08M(-z<E5l~7Y4*zqpk&bU-u5z;>Mp%tPlPp"
    b"&jz!E_9C1~eonFy^?F70k=P&jiT`hlM^WYx9(?d~x1s|RbO@f;j8Z!ld$q8QN9~F|0orIj1hQzyGY8J_)bkcUm&Ng5GzP)LQf+8-"
    b"E-62W+<S*fUZ5a}np#&>-TJ0=^WI^{5s1w%91vRKrJX{8W&=)Xf%14qh*%ZjRV!dagRjFQvqoF1vEQZ|*gRHf>J<tmXkBO8W@n0f"
    b"y5C;A2>Lpu4zvmhhI{xaCumNGS+iDVEFT^_hi9j6`fn>JPR`)`MgY^`T3&QK)waSN)%jXZV;Lxlb}quW@&PDHB?9(La%V^(nej3t"
    b"De;o8VvFUe3)X?_($s-vzZ9IB0tj92lvuXnS65rmnevO4-XwOd(;*Jhq|s6?YSs4JC>H@Vkc;S-5QR|`09LkclHL1DXawarmKBg)"
    b"EB_I>-DaKmUwXDv{v%8qNe?^LKV`@^f1(C5(@-fQ5i6-($J$tVuduExS?9KQiP3I1ldfj(P33@*I3o|Q#w;Iv+OVNUX4rKeHjTT!"
    b"Y2RrIw7En<q>Rigk7;UX5yrM%{XPufG$$6Sx&U%svS0P>3Q}c0;PD&c*F9SAJbMO*A!^HA>jm+7{{0IyFhM?d7R>!E0OZfFmp8!O"
    b"EtkZ;p;C0|&#k+_g<6AN_gG-!$w~hVz`+?Zk6of(RqNc3widyIKeOJPzwP3^!D_Z-77+E9{_Sc;#|!jp94xo!61hqW4%Thl1@X$A"
    b"IkNH6O$ZNp2ZP+Uk_?D9z3xl`Z>hgG6x~5g#tn1NFF~zJa`#!rrm+NS`Eb+@DSfq#DW(>hsIan49BUm_12~EJvff~Z33?pBN!~%@"
    b"j#4R}efedn^&%+4V(#$#2gG2ZZoJeMJPW|SL~4V&RnikRu-^g_;i^?L3c{*Txm))k)kaYh`Y6z@fmXhg`>{^_ka+6VobPb%f@rxy"
    b"&9grTzU}QrKer;l8^RjR{4Ki50Eu!Y^!-)qY=M6P1fGm+dS#)(gt#(7bU>9p8$BT>QUz$Ip|nULD3!zl=lpSb6QZ4u_rbm9E2qTv"
    b"2^DkDkLojVp#!vU;YP4*;<vaTkw3qW!@2za!^&T&a*_JRn@RpcD>ZilEyxF}XomMKMkC@`<o`eya^mS<uwA-zLi-ZZ=!rM-H^04E"
    b"-p&|aBn!M7ogAOjlV?S@R;q&^=ynuktK|nSEgy*zIO`MOwL?G#I3Hq|#Bumgv6fK&S@-<hdEXlhLGl3%vn4Y8?XUlAjbQ^>hvye8"
    b"avj1<$AM?ntBuB%yPDX~K!5@H#Q}i@b%&$gzyW~;u({>b+q=$QV_z?E-v6d|%ms4mZCfo>{BYEN-*dk1AC2BY@n)lzdh@PFLKQUC"
    b"P?bh!qwcYDbT&dm&*on0`EmcWhc6oKmfop%DEDPLrMkLpWq|9o-{;m=FjKXu3%G0OGK4lRih6(sfLsTF1WVu#wzuzt4?%VAhu1#r"
    b"i@RzVU2l_wQeE6EwvU3C?whz006W5~qxtnJh;Im5snM#!<ip%sC-44Jw(er<<UK#G(T5+0u@~Sz3!~~YTwF3ca4rVNhyto7_xDx2"
    b"zwv;ESH19d`*u47Lb^S@-@dDZ&=LiHylp>w^EHrGM;Nt0b+6UlpERdC_5JZ~+xOju*Y@1~{Z?&ncW=M$*8H9EblPb6`}<>mXIl3g"
    b"wRWp9-P;>arhC)YUfq7C-=+e@J?n*4uQgiY554Z69`(LaCF%`X=GmM6;N<J>pyv#F@FMcD;|sw5Qe<Q2o%(mx(sz>|8$Xp1hrdIr"
    b"^xZ$&$Szj<<!49T!B;qj&uim)qfxV;op(=rG%26gcN@*-u6W|S=4aDpy#>!kcq-z9R%5d7LABQdfuQ#1zB_GB$1tdiQSXSJ?0e(7"
    b"*Rr3T4Z5dqd-P~J9Z%c)_OpQ~G99;DyL&cKZ9pPgqLab<UbEr6Z?v7^s5=-PSfM1dFp>a|RlaB2A`YE4E}F9X^9f!vyx2lYOQ^P5"
    b"PPg{($+OQs`%G?lNo}`0yoa9zczup{^8g-*?HtHP_1Uw5zlwnX-$r+SvtgCGK$36#twyz`QS18~-=Fc>hw7OANf&|R-5#C|&qlfp"
    b"z+JrxoQ=3r+$J;ID2TmBzLyntzA@RuLY<|H;x-?7%lKJ;*tJMJ0G@fiMCCZJ8r?gfb8|f2iGy1JLqhfd!caId*n!cE(B_fN5b!P*"
    b"=qu?km^}gr+t`9TaThSM7ZqW{87^;tvf|`2H-lSf=);VKUc4>rga8SLBV4KK?L=BOcsF54W}|50KywV|q03?loUv70i)WIi^B?{A"
    b"a6KfyXa%885Pl>m{^J5+i<jN`BdnFMCIW;K2JiG}*#Ad<)NR2NWa5%i4Jt*?R57mkP5(S8wpUZnRIvs>Lo+KjR60MD)%R+E$JAHr"
    b"5H=$$;y9QE%SV=P27K4WR+Q?By!QYr2ao5#AGmX3*l^aMc7&EEZm_(;JJv_*K0x~otKQy{3LctVx*(UW4wvELHLZe>r3xDDYqyae"
    b";7J4rWyKntooHx7tm`Tk2pR+A1?r9nA)xhzX!t*=^(n#n{KcOO>r(E}k+!=A#3OSbc>f+C2SUGr6$hp~`OR0J$!~GZdw_aVda&^H"
    b"!qhj%UD7j<A5O!$FY4iqZ00dv^5Xq&0x|Nbr=IWVjhVn?3DLU#G6sRvN$y4u=t@*Ckar&|N_8~;TivBQ%5o~NRO*&CRfMlnsW(n^"
    b"*KGK@sX++^B^q4CLaQG7TDG>nq`oGI2?rt`-#Wq({rty-c*UzR-Xgu=o&O>sjff=CY91?B2B15M3B5F6ap%UpINLBsh<M(k2mH3{"
    b"c`Kw-f&dX!MR0;D0~PdVQ&EknpfIh7l_P<GUA4aU*;yg-zxTbw0b%L`qD4L_hZPa0zTLUOjJzwtIYFbbOPdhdd2*)cFG-(&?8uv2"
    b"d8r2C4p~lt^r4v}quCW#5arbySo8@9IB3bXntN!!a)Z}u6{~b(efgzTZ<gWbuCD2jHL!_ho`G%-DYEeyYKdS+U$5{UEAl;`TvD2i"
    b"Ef84sxzld6Q_a<A&bgyPxl@7zvQe?x<xP8XF%QrW0SO?qE}?JL2$$yZ+V<-i^*i?^=|?lw59$k9kkEAQmg&wiQv@JEDVXk^btdF_"
    b"!{K`w*bU=g0;hm!_c7@_JfEP=X*4mlET3Cvbl9qmrbrFTkbIItYcRNny=wIV<YACmKA@E&9))CoXg$=nAL`ZoDS_E)(Q1_hA~njS"
    b">@l9zXgbO{n6xoA4c@m~Y^K;fzQ|oe;6BV%Y!s}biBYXAQvE8#YUFl`@q(_W)5syWULyxraxkvNQ(A~Vzc=a_U7$(g_F*8uYX{<n"
    b">OrjCH?#WXnL+FRfVc*TSrR0!Ngf0mMiqCV&+Z}e&QtHfeK1+xY|lt(Csr<8(B+OsOLv))@)oD3sa+n$b^R6UuC#Xz{avG`y_+_T"
    b"YK?>p!>C0+2nimVyA|XH>EHHL_gV6<(PRm4=Y`kQEM2!vwQ9`@8?xlq#UT{cZ&1y4ZcSl*k*$h^{Gr(_Y;0Y%-KK68aX1{9x7?^E"
    b"0#=G<ornV6x=JDkKW<~Ig!>$7KJ?4g!toNCH))i0LD*S+m_M7;x7sv2Bv~|TH(R(NPEcPMuNEk8phA~hK>vXT`48}e#L*-o9VN79"
    b"T!BP6yK&Q<s3r_Hpj9$DP$mzCs3LnI9apFR(z{W%@ndAAK~$;`+bp@g<qF8-C9#3<&y`~QPRSXSAXvgJ0WC&I9`GMSATF@LKKXP3"
    b"|F@+)7L=(j8jpK;x}@hgE1uXVK@1!IdY&?o1eq%F&{%k74el#T$$NMW<ykK+Bz5ZHOG^rW8#I40S6sHyK94?JE#qK<9N?CB6D$z$"
    b"K~BF6&$L;1kM@wOn2gy=3y;v1;HCWT&?5^91BpqIM@CpuYeNC3pYV;r^^FM~M_<^208+wc{)sEUdIb!9Ik7N=51d)NE7&8gM}Ke<"
    b"(mrWxW>L9C@WhdY0Z!9_^*kmN#d!c=x@VdcT3L~Cf|gp7BXWk&gk#qFG4qYmsQ<7Ck<VD(MC8!SqJSNvR$?X2dZ|T^!e!`%Ga-X8"
    b"XzK<}M^w$fK)LmW1tNw|+6E*~RjZ%D0ZkwdVj-)NU^GFuYjdBKr3wUh(4#30k;rUF47g7n2dzUKr-YIWUHpiRie`3c8Lh&0`_3%9"
    b"?x3i~?%hlETci324(+=u;u{$P(pQ#7EP5v%!xOWjquRl<Ren#EQEfvR_5E2gGI0+rM#lDrau|4&Cxi&aWqnuBYsLQ6C0ix#vuff7"
    b"69rHBmJDi3z|EntIXHW^T5g5Yt#P=TPh#POV~J}GJF|t<EW&={wv&<4PW;4CipjA=|J7tM08uyTMaK7)?SwmOotYdc|HM>vF|X-$"
    b"6H+*$4%@S<LE^kCg;~XtI<Xx7I|WnOTiOG=VwwFBc9cMSN~Jmyq7pCk3u_O^!WIZ4DN83Y_f#tpAD*I8Pf#jSXTjzrx1+=o-yl}1"
    b"-)V{^mz?&*`ZX7$%~P)Y9tfZop1YDe(*+2SY;Fw!idI$?&N}D*x<y@&ho698U;j1)`(5#f{i!|yk%&o~`}dAKBb-|oSd6)^@oIRq"
    b"iLWo7B>jkCP*k0q7trt30*xHpTcKV3!kY87LMF%ua(5J1gjBp!H?rJ&_fhe4Tpe%ap-0u8xC}_L$wuxi#R}-4y&-=p^bpB%2Tf}d"
    b"%T8~Gjw4i>$Kfg60WmLJGU29^BZ`QUf>Tm1#ERW3R}7-1l>7KxQZS}v{FGbL906#URhR{bkAo67p5;$Usnb(m9raCLBK57z6*~A&"
    b"S({w;AlL5{bmImtBOUQpb4S0l;yGd0QAg>G7;)&;i;B>a`wLcgLrZAWT~WGJDvWo#xFQUWFCcVyLcyFYl63cRQ2#CggWQS^O_gVa"
    b"kwxl%^uS%QTGf{<9xUTFu9>*#Fuh+DD${ioPua8Ffg>WjfWsd81BwZhmr>~B1gv5zU;u$B`PJ*HHFIyr6ZfFl&5#`o%U@W*k^@9="
    b"^RTo1n4N0Lyk{F(RcV+5bOrV{UVr;2X?e31UQQBrQ#hVgFk8ZQ6m!n^Y+{n6*n{M;PTUSIB7Ui394GuQ&7SK9bvidYUQN&juU@Uz"
    b"#r?Pt&XteqlyHGOFbztaIeVyBC%L+-@;9{dS<U>CEqL+_t?g5>;&>Ou@^DXb(tK|uxc*M3R;^d-W{4L%75hTnz;-gIBD4XxR*6F}"
    b"9;);>=RSJZd3`Z-x)(?N(Sh6|AOn*KF<s3F5?fi}b*#qne{M<JMsYh!dUJBc<(pr;=$mbMGm>qBx#>SHg`cX}cH+bkEvb+-$@NtF"
    b"jjBR)D7Q-H&1yb}A#@54DL$Wc%9rYxLI2DSl+DI-mxhe#(^QCcKI%$M$X&^JYsO<WrkX@>gGyw14&@ZC-vzo8GOrL16tk@=u?XOW"
    b"(IizZ!zsOxQaWAImGe3Jf<9z`F(mpo!(fp&Hw)sV-B0emfpSRB^Oco6eyN?7(1YANkL06HQxlwe`Z76W^ECD;ocsHW4B5q_70p?)"
    b"b(p|BUK$nX>3UpP$Dy0k^SL#k%2xNys5gLPOrtFX<$&k}22{d>(p@h7+l8<?g*8vX@@6g^Ipm5Y#9LBk`EVqA%h<dpDjM%5f<>C{"
    b"{9ckmF{1oN)<0(j^AI9gT44}Sk(LG(VV_VD_60~{D$G4u_UntIx4n^FNyyaw4O-p^Ah1!G6I0zG){p5euz|(LE?zzeR=AT@@K%&M"
    b"QhwH5|1%u3d~SfPW#lfB?qSdK<5-n4LQ*B?Brm$a%Y(RHGQ-d3R#%8L+vksGO;HhR5No!GfFJQtwSlZEUy%w={Txt6ghJAQ`?2RP"
    b"D2^eX#%LYvqLBdwUKE!BUIa&YHGfPwVq-2{O_&?zGYCB_pSYyb^SCU8$=tf7<>SIHp>SDs9CV3roQ$lgmq%X=T+p==H%=>+qWCbn"
    b"U4%5-h~w2QJ5%|nKDT7V3^H;nnvS)69kTV<<^ru<Sa=3*6$o5Z!pE?!Ca@e)K+6kz3m>M)1={;dPkddK-+?m~UL=<B!lG#zcpuo*"
    b"O_^Ae)k%snB8l)2Yd9!Dsh(kLH$?qhG%hA6s4!Q-9x4>t4Hwqz8<hT_t15}Wywu}Wz>3R><UI^fX?FZ2*@99Px}TL+PwV=p6Dk07"
    b")PLU_yiEtAP(w(TS7;Dq4+F#eYz6Wi3$(GlW_VAtZ}`b2VhO=7CSXsKn_n{*=6t-Cq8?ueutlBkMza8|+9?dx^NAGHg$hZXJ(<<d"
    b"P7!`Sx6Ti@)s101cNg(Zh&;lK)VySk8Ly^OAcqt;kPZ4^6=oCI2zP!87|1brO^a;AWD*D~TqUX(GZet_JFv?rv{OnjxHQ@JgR2zw"
    b"OjX4+XR*E}M#odF5<&||e}|<k*>A}7SQz0l4<X|mCQGSbh96j2c*)0>lhk=0C*$rElYagr=mBREQV22r%Y)`sSv*wpKo4`giL*$Q"
    b"5v<UwH?@rEU9?Q(t(3TTX$oXH3$ALWdA{{k#fppCV#!6xzu%ez`{W}P6Kk)zh5ZM?05Nqb6wsc25)P=fF>pW^<hA8cQz}+Nkln?v"
    b"C#Tla3vzx4=Lc|X*K{<vOXi@SPc&0~)XJlah*GwRJN(TiHtCl>q>W~gVnkT%r*I#I^XtT#gTfF4J!ae?Q`6;*i>C7EI*6l^=wy;s"
    b"VMCL+!jZRmc7olCHBM%gLhC^_7}j-JAIQTcJjup|!T{5_h~s<<$X~mgau<-zUDU)pwTsXUX5CK0k8Lb{CA09!@<Ou}w=&LIP5fk6"
    b"6fdyEm^<1?v(uDR&6t)Ol#b*-G#?il_zjg+Yk?A@6X%qr#<b|CIzp@BqBA8i&Ohkm6p_h9i=CWqK!MC$l=LPgqLj`0y8J4XSkw`^"
    b"n$GD-no|{c_!L)K65n7K*>>4_34OEvDZvlvi2ykE6zMfbn3;%*IW}?KqdX5V9;D#R<zEuxDFU5PACxh3gAC3G&uWIxYxZ^}kuX_N"
    b"-l2%h9D={m`YL#BsXP#0ke{;BF{^0s<m9G>V&VDd2&H}^3%(S)b^(K&VbmRXLW=6dFG+*KtJ6uO9GanynyH1?$-@vGfb{X`=(r@A"
    b"XxfzGt7g@p)Wuq0UtazW|EXvT(n-Enig#HjyUw}WtfT*^q}@Y0_*>p}=DWW2PLITmpELJEa_QqWaD-Ysxsa;J>kmV-{Ml!pouQ*U"
    b"u>Z+HI6%#a5XbcMkQb9AV}wTGXW1cGH|rD4=%K{ek$5#;L?NmwDZ=bL7QZs(9%X^Y<ehgr>0HvID!XssQCP9JZtaS_2o~_KXja1~"
    b"`q*1rlOV>@TTpHbH~_Tj<_Nq{%eW-cA|GPkI!PZXI4Ja?;<*cS1#!aFa<N+SZ8Qe?5#NGaAKrB8do_bhA(Sd_NVLG*^hQhQdc??t"
    b"S{I{T5WIK^EM|1Mg)yEFuF9!tq${_%jOOon=$a@4=5io{PUezW+-yE^v00&GLqu`aNezRoIt~USaGa_aE*?u|Wy1GH_%`w2k}F7o"
    b"i3{}JV_b#-<E^nn_&g5gB?_gk5ca(o6sg=+3;Y_%*gxdu=sw~Q^t<61B@Ur`;l%fn;JtS7HVs+yFr3BP;*M#0?*zBkRoIh6uGleC"
    b"-Y-`%t}|=3Fjlj$_%rjJd|_rSnNwh6*IEQ~v|=R%(AISrPDHffZHxg&PDZ)cx_STyn2L&3qWH&^Buz_MnZE5nPhT-3PSb`z)&*oX"
    b"m&G0dlA#MI#;cWy7<}u1z=qz^2QL5Pzgm0NNf0J?!r0K|LF<ZmK^v#cexjM)d~5mf-<QH;it`g#C3FN2yc^VX%>VY+e?cuBpoO)X"
    b"t7XRGWzq1h`#q+hxDDnZUP4kQT2~x+|8j@-GHEd$I9xQAp|H_ZpnXtpU6rfx0v53}w!gy==k@Ys?Mk0`3?J5{`2<e$l~r%-a;Ps-"
    b"dFrq;X-87y9a7mOISoLcTixMdzi*edjv|w%L9L369X93G5G5JY9d>f4NNiWXmBj^RJ@O)A962D$YK}o89Mt-j>@WM!Hcu7|Tm&gn"
    b"l|>^^y;4|T)!wP?DO50ehxpLQ#LP}j%`pf(D}NQii6d|ViPFbkkSf7<A0Q-{hG_UQHD;L)Mxzo>H#S*mbb_)H!MM#C=DEYL6;=4!"
    b"Y%ty&G}>3DZFFkrSnUs;ys3PmZ$MQ5*VHV?&8LMxFX$3X%0WS&R4u(n^5I7PNoL9Hjtsh<invaTkcqf1j$P!upHHgKYYlP|D(O2|"
    b"EOG2GjRXc0`Eb2NMeGd{3DD%X-T>AYV{foKlk8H*(t|MQClp1=K~*Jih&D%gVY*V`2t7>owppy8=$)hx6^=%|<2PyUA{kmo{FR;T"
    b"@E>8yrO-25U*a;AOK)aaB!NF2Te7p-*31CI@&ZOuK`uA+h1RGeGEQW*E%e&qBoi=$9ep(_$qCo7&%486&RmFlM2d9|Oi|<_x-q|5"
    b"Nqn2xt+|s50xmxkEL`5UNdIOIrK2FF9GeA43)}-Ne4}CJCqbO^_iD9iZGUIt`|bUmmfPH$ws#ui+IUjigD3SJ-yH)#<JtnioBna{"
    b"w0lC)C^$}ri1I@D<3yoB@3@x}C*(R<-mJzPA;gV-i1&6lPDtd>K$`I5Z5ah<`wpRQW4ar&RRRBX|5S@3(%v6WYfW#jJ$CnYo8ErS"
    b"-SNlXWb9AtwbppDyIb3B>@=G@btpAyHKx<aKBnkvPRIL`oyl%n_WDo#Lp?f)yHl(At*Kw1?!&}1Cli0X<Bj(l`_svIZ@0eFYVGfg"
    b"y+(VdxznzBdt<i&ov5|;>r=o9zb2t#*qj7vt?f1ZojNAio9@-2&VFsYTWi;w?Y(gg<Da;V-F<(uKi%KmZ@aB&qvd+_$+*=9pgS#Z"
    b"td^mR*<HSM-W+#_?=<-Jy@uC>e%1HdwVF3+)S;)1daLev{<Janc6RnB?J*3z;kR~n+}7UCZnFhdcm2k=vAegY=0d<t1#L)1boS=W"
    b"us5Q2JE>Q&Qg107&u**PHeU1@=R{lxiIM#i=cN0#k5M4THVAU?p#GhjzTxQX@GIx|@QCzX%o9!Ts}x)aW1d=eqgHQiHENAEvOR!R"
    b"K!x=&s9+Q|9z;#yXp$wz>R6d767{svzND_p`g(|rRs#3!Mc*0qPkIAqc-TG0*UiSWw->$P$Wb9@zUrSIQJP8HpG|QL-eLvkf=&0d"
    b"w;}#TAwy+Ouxyady$=8$1_wRIFibt-Sz#+s93$r5fDDzU_K*1Eptd*u$-X=|*s25H*WfTK6yQYZJu#z8IY+L*Q9y^7SfvDvV?6Ir"
    b"xDf1mNH<|181wmnmWe1!unV({7!wCF{s0%#MPdYBrK~zJ8m^X7NMS^cK97Ps6mA4O3M@Ncx*&^32e9_n0nl;S3R^I+3U-q10B6A*"
    b"LziOO7k9Bpbiv}V5C$Q545izK1#c$KV^CSL(puF6BL^Kh*gWjDq?iG9NXkfWf~^d4<q5t8@`vKdh*OKg>&U&m_0?=IFl}Tq<(eI7"
    b"5o3bA)JH*M%$tw{ZQxf)TC=KTXf_x`pYWuhuOL(`fxG?qi*L9Pp{r5{&)6#R*CN3Ubovsv;{nb$ptudf%5vtL(GIw-;Qp|~KnB{="
    b"4Z8Ur=NEZlnB<SY+@c_P?K2VC!9X>-{1<~fD;c3bb&suw8kv^OCo8Qp!sChpL2|FY{1U^xa}<GBm|B41IjVQ;BTZ2q$?LF@VFxU;"
    b"0{dGtuzEf9uFk-k5}GkfDwsXnel=>Tg%t0%Iu^fA%p*i(Ql{yNZ&$&N5T*6Kv6T*AkT05Go}j!1A!VR%-GotWZU$ZsZT{I>Sc$pz"
    b"cQCQG^&*eRW5=p9j5%LQABG^-am|c}8^N!bY_!C3GFM18WJNK?Hl1Rg&~E|qW_dpCBUsd@q>2g-z%lq)<Mp~GuqMq=N3Kvs>$!te"
    b"oz;1U4oBr+Dq>u<k2+X1E|?)w2D?u7a9#_JFx+9p>TGs~>+x`N4xlmS-U9x^OlI=bq$6!fbCDY$Hs-@hM0!N-nQJXpV;Lb+oUcC8"
    b"eHBhIh13<99?Q@TVm7QK%_5BgN>y2?D;WrAE5VE;#-g=Ne4|bO|Gd_fW>TL+k>ZIH0A3|CmT>bM%or5@Ei)!^g3$)0NU1FA(mos>"
    b"NtyQxmU$PmRZN?gi3g!=ax2DH({$4+l0bVOIKde+C9z6<N-1-N><J=Ti1F7oBg)Uw6PhA&OQ#0ci$c5$n90a?)PRpZIkDyf1LTh4"
    b"q*jZlT%rNljGl=krvybqX-ycQh^od`;KKQPAx}zqLbJmB!9>JswJ?D)FJx91^|_T&NyB6zVvF!qV@d-!W$z*4d_{t6Tv6sjpXqZ("
    b"f2(AUf(8VoET1g`eiI)^r7tsFTn@cSOGZ~~l|*#-<YeVbQtze3%BR%H=pRU@q;WvvB;-%4PABrU7EG^;DY>aEX*4v?ME#RFrYgDT"
    b"&*tZXk&m^LqwtXW5x%zV*sw<ZLrlC{cQkB;J)Cn8=jv#TOCF6HtDBuOmZvb8t`=K52_!i7A7En(jAasn@lrACrEqVOX)95US8rQ*"
    b"2@QCxh15{e)SpJ(x6Va(Ff!saw%B`T(7PD+j$i`c_A!tyNuMQApdw1{p{pk)rD^c9dac<~&sy@?PHPPlQ4&dQMA=DF-<Qw)r|LJz"
    b"1D3utJyE|UpS7BknlJ`PjR~)OVOT#3*M<YimPV;d@N}=xPrRy4&xDrVI1!GMI_00Vs0?Pj39;gMw+TX#=gxfcQbH_dHDxEg`74x_"
    b"(V2OZPD;O_N1s?N{HTOB>7upd{33U5gJPMllBVH(^2017yI^%xZ_ENTAb2ZKc7#94?;-BA$~i@O>`+1bWftRPA`ad;;>kq`NhcUB"
    b"qIBy%Kp#8JMme{}HTh2@ksHlH#Bc)ma|d?NJiiq0cccioe>4N3REhg&Jp^SQQv`quNDcFvg1DnG+HSfCuoHc2c-$K{YVAX7MD}d;"
    b"`T?gz-J-OI!oCX-(WPklm?0H;2c#XG8#Q4BFt8m)gO;8>=>1*7#26GItHHaf)~b-?#=q+HZfCMyM4&BNcd@7^z%&{JbT93$Mx#bD"
    b"6<^w;_vgE{TEo7os{A^a81jueSw>FGbUORoI_!?x?RwKX7iSjY&D#}-+~{?HOxB#UN&$!P!Qx$xbN24&q;K6pv2cUg@Tud1#_a6V"
    b"FEJatHRD%9|K-)`SAE@p`_%i5$4gZgvza48ZC%!`Kss$_-+QZwIA7_OX}lb-;ztKV*3Po;;i#R2_s*>we{f(vRU7gmNEMu|Ze6@v"
    b"&6G;WAbWHG-EiVXAc!H2hXNAdUdtnAX025Dw9+7dldCu@0EJ!89QJ_tvST%C=4xP`3Kby)%hQ9D`+|(8p=e^pf7_Uw9I8{I<eiaU"
    b"#p@Xo2TGAG^wi%~t@?MsWtINnV18NK+P`{P{s+6lJ%f3zV(PO+DbJv|@PjizEi#aL5s+*qlXZg-bJZ~?BUy3Xg@>10vnk~z=+x5z"
    b"l;|{IpOH*yK&kZkQBInpkQNRf0iwMR{-Xw81TMsB#{0~{A#iv{y<rt3`x2Jav55ox@v<VJpsZ%uL#eEWZ$7W`36&dPEa$vPRTfT{"
    b"NsK$KHs{-rV@8K6>X)8-)s02&FiRwf)!Q(E%56q)j0w=7$aJ-7FgbM0IDo0E32Mn*lazT1fH_n89@l!2+dZtWw!JyK#f=L5$Xk&`"
    b"xWHs;DLSB+#2G}wQO}lO!~K%YC2h&&)+(9Sb!<km9Y+F@mFF$(gRCdB(iBUcbPF57D>F@tL1!5WwWx%@yA3BQ^pVD);c*~mfj1)$"
    b"?N#21p)XF}fg;xiALUHEc{Y`d^9+v=83MMxlV7*s=)!zAd}Qa*WyO|d+auligp#Xf`iDwv%Cbr~X4o=m#ha<*O)~zUG~^~77R)@y"
    b"ZsznmWgJ)uvr6D<l*^h6H9n*@7B1ALE=<88f=(+5zX~Q+4yvR4v>Q9-JgRy6V>+z!CbNtm+SLmDn&mDAm_f9cR=w3W=?0H{17xBx"
    b"Q|T)SnsfusExM|d^2!x$E|WsbJq(pqX!b2mU#|g3)fBiuEW6s+Lb}Lq?QF(dN~Xm^J_wepg+SdTHasyi+Zc3FBzcTcJVN&cy!6r_"
    b"v7X9f{}&3PRkeB%1yd609hzNl=DU&55=xNh_FL7_P=!%rWkJ2k=xFS?g!rZem_jE~J?NiVXI<NMPj8#z@z&ZE&J02Pc73n5Lwt8D"
    b"kL^xNda1B?vz!(ids>V1aK}rJRsj?_D(ZzzXC%N)dQdZakd4S*)RkJhU{f0MtZ{6sUaT8ldi(?^^(;M7p1HOCQG~h>%m$+|d5EWn"
    b"1Nf5P^$kMiWrX!C5OI8@`kB68eX^Ui)+Q^NH}*URpLM_#qU#N62{6`P5`8(j>|h;|?1(b`HUiD3;eQ%zjApGu`k}F%K>h-1d>v1N"
    b"t%O!>0aaZ?j;ZSHZ4f%BdiEuoP1mm+t))W{6A-$CjDpG$_MXsph!3VDXInd)Xtgam)e(a1G{DS2WCA!i8}$w`MYMC=9UZ=N&Q6cN"
    b"waZT&CLBt)fJu}Q3`Nwx{5VJ?>!56v7yDI`p66WVsg;$H<e}zjE<;QwOH65#sKXk@d~T7Z&|?2A+Ihl%UWWCWgtx(5`X{KXmI>ZQ"
    b"*fB-rF^(rQ5R))NGovQa!^U3m0pzfRDP}i4uhcJtGs|2e8_gA7F(-FqxwaEJH=l-)Ci(0Qzm`O0*DF~XG;|UdmT_`_U}w}GqGvA!"
    b"&U~53#eAi=8Ep|kFVmafj0~H*`$adB^~K?4?$3;1#W}ZYX|4BG9(os{coIfKhALN?YSdJ!+ro6Z3&ydORZ=p4mm;vOIn70eN`v=~"
    b"iok9loc`ja{FOyBjkib^)U0coE&j^Y#ZaeDFRPdvg7tb8SJ#p@rfc+XL0Gm7CEx+7oGipj<q?K@a}8lgnD-<WR)!j6D9~Pt0^#HI"
    b"%)jbz$@-esrB2`pg2YA!!Y34y*rErjpb&touwcvkkk#F|HZev21Z3t6Qi6L~PgC(~Ei-iuuU5-om?BICM2Ux2OIPDb!K@~mAYD(m"
    b"VpuMxB@tr{83{43t`}mwe3Y4B#A&+5a<vK_tke!@NLRFDc*J|@5#uLMbDjvL+&4~~GR?0m*&Bwjg)nrsW)1v})w#O9KIvO@=d7BI"
    b"QVO4P`z8ToI+g=DccU8@Ss5J5*&YNv=lYiPx2g}4wxo9v`cjfR7%M#29qpZ*@ux9aZUofhWi|p{VQ18jS&gaIv484FJIYp~94aNp"
    b"zi25(=Pv;KQ36P7kn*OU>ukgqKgkI5#C<9=j8w+XPAaL#B&WO)Oy;KLL7=$li_`we`El>0cRB)WAvbR_gxA>Vypv1B7f+6^=dp2e"
    b"6?ds*6Ykmxcfw<#kWFhx%kh_ma3HZ)Qv}B=5VxYow3a`E(Xw1QRpip9LyHX8ezeifEDC2cKe7)nD%sMXIoJN&j{?tOBNB(tI7%@y"
    b"1$1zh;bQ$_*bl*i!iyuw#AibIC^*c_@Vg!Pf<mJZk9j}}ho4jfoSKz;PGK3Yv;pbpn=+Sy!>g2vGA*X7*a+j+U%H$t{DonWVO&dL"
    b"06z@*r{6kBP8$Po3rAs!6|Gw~z|VGTQ;{h_Ihi1x?I{S9c3x>_7=%L@L0Sxg=%AglytPHnrj+4G<^o8~k7j(7XQ`r@smOLOZDoOF"
    b"Uum`~@=G}-fm1k?tZ9~6h>gUAnW$_jRfL@I9iPJZOq9AqEqM?-6b^>$y;G@CvZn+YmZ6$;GryiRP7;PlsE8ei8B#!zbo`GNtIEuv"
    b"lpC_~DG#Dl#Ned+28iVG%Orh8j){*(Zyb@&Q_K`cE?szrVtPnMXI`|d@wIQSI+W5nY`eqJ;CMJ1nhS(60nl>I;46t)<D_Q5J5Fl5"
    b"%>y#gjHCO2A6D`%)G{ldQCW&rp<GR^^jayLmm^hU)Dz60hDuTk+^gwyKN$ins!-uH5tg=*Ko2`M8Su$GXL?*ld7q%n28FRMJJ({!"
    b"0kS#lUK|w?<PFRjjoEWV`W=7L$(h=sR;Z(V<=IharQP93qCr2<vs4d;o2nrwOF>I)LqP3y?Dze_=%Rb<bl-Q6&rXHM-09iKIsEqU"
    b"xaV{a4=)DYQLk`vv~<7?nGQJVP1?et2nyPwkn}FWb&^YVgp;x|DYT5b_2(;b#h!u?#uKPJp9a@JGFn+3pgI5%Q^~<ubHOVi#$a69"
    b"!b6Q>%yz7E_@fGQ8<YkDUsr)wo0sfpY*P$XER|q>>hMh2@tdB2Sd$Ya=|MB_j<0Ok!D@$i=4{r-V48lULZKW&@mY9%?nc1Ml-`X_"
    b"j`?e1J3BxX6KYn`LuE130!SeLf)f#Q6kpWo0G-4{WE}bAp<0+jY@HRRkUJgk#*HF>8mF?w(UNnsDBz%hfog-ZrZM?my4Qjh!M6&!"
    b"ibZjXMRBhwRF`Y#=?~PS8|VaG|08ctP?&AN=g61Y8BK;3ECmZuSlo<sWwaru653fsGqh7*;4)NK^B-1dn}c9X^{Mo69rQGVC<!L-"
    b";*O@Q3g=u>N^A#e%JCQzN(;b2h4qLEc)I6eOIa&ao%;TS>Z*t#tL1cSj~Um+47g&Ok|k(!v!HbD9K3{CE^1rH@tE#BN}>%K0+}dv"
    b"I8czqnPN)$vw;g0g{wsgHcmx4EeLGVQjcRe3gHm%z~m?Un<qi6X?_!_veffD?|@U-ACpw<6?e4^qagnH3%h4x;Cny1^H)*gB_hF#"
    b"h!UEI{z00+Wg-F?qyo>v*D_SVO9fX(?&2`*vj7f2m~EH@w4KA#P^Um*jN<f5FjYLL4)`xuXAjo6^P_zMquT0%z(n$l@YUNI`*ZJR"
    b"yM{rH65aVv8c9t7ho3}W#c!r?6zFP)$Su(KML5@WH&c;L#oSNPjKl57^0<|8(aXl}f+xw8YjbLDD^!Rqmc&hE;pNs}m$ZWVTSeU?"
    b"tvKE**&<@Y7Eo+|8CN;5!wM!8Wm1??jPZawEF6DNv5oT!=;_2V>MeZ`d0n`_zptW9;UP;VnlpZvb0aC5qoVUsbN;ipZ#g8z^nUxU"
    b"zJ*e>A8*^{B5>6h_UJ7oYv%YCwiF&^$2V|h8~BqT61ExS!zwnK2>m4Yp+?BX^iixzv9NR^)2^VSSnny`=!hC+yx_q?n>d<({AKp>"
    b"7d+;!DgQS+!rg_l)on2MR}U7TI=bEQzD)Y*XWe2&>qc5##kxt#E;jJYzji&eS2O8;iU=4aqeAh!`lm;|Zv-tcsPv^tn}CZd5dxt-"
    b"xWpvUDpFII*VC+2zLK4n-R3n5Q9r{SXC?jl;Os44kFduc8t2T3<Nv~vR2=>LB%vj4YX<xxE;{9{@@J1#d2sO(6IbUr2*hzvD2c<_"
    b"oewMtmypDme^n_HSX?TLKyUO6<Ywq?shpw8qK$1u_|&S1Ao8Ldb^$itEoKzTFU*sp4l1CRfFr6v`XC|#_QdhVToZGn*%RQC&LC$)"
    b"))ouo`L-5RCjVBgj*K29<E<4R{c4a22O!6j=wO6*F8j#ZbrlpU)eihWsly(;q6+%FK5_8NpVl(j>~P}GeT&=yk+w`I!koJTs)kGg"
    b"8j2`d^tlN9hmNfr31k^sE=TXPq&Ht2S{M}&l_!r{RN|PzHL8Gq6ouTJz>ZZ<3=p+3rh+ipR~!32iU>Kt>TthPanyjAMIV3RC&2HJ"
    b"9xtJ1({MH+b~BFzXeFw*A8@zv-ioDLJ8nxS{Gdq-ct6*XP`4ANhbOkX3~vL^!rVks$vo#szN*!#brjOvz$tvE!l9{6C>(-C&`<<~"
    b"P3X@;4$L^6ROodWxe*dxSri5m<M$G@*um5p+}Co2!quXqcvZHwrFoB6m$wTsWkwze;+w*_I-L-!gss~5QXDnUqp3*9nryD*%@j_d"
    b"o0Qo$LX98iUI|{~G=@6E6k@h2V)09Al$;6#RzQ@a!+iE=$X`&87z063Ro!%0j2Ofqj4q><Fk}SLP(p*AVXRv68u#ZbYwTlUamu%d"
    b"tj!h~AYd9LJ&87XE-n2?*zbc#g4rIwz?ipZqj&w&x4_XxoV5{nF*3x0ohafGFMXNEhRnM}8b<)Nl4<ckNUs8{GfLgTx7mP-SdtDY"
    b";D1nPR${cuBgwmnhCvFQDxCto(##!W1YD4W;IO3&omjEwY)oxK9c0$@lA@qEOHK_avk;i}ph7|EmD)oA16X4}N`WisbySF>t^~^g"
    b"<I|A%X#$CV126(`(mTCy-VV+#&e3!BlB$;M_jK<bP_A?js$MGm=*gGI=WmcRr5k!@wjja03k(zfJ)6?c{hgC{f59(J`K8_#U-t2@"
    b"rgb_+o{_{w30O#v0(7l{M(h>68{eLf&m-$FoDCN)R(M>D7m?#(IBbCBRjqcduD<Wq_EiT{%?dLdY7_5)xV6U44&XPuf2+N}PQBOR"
    b"yw=K%bKnfDYv7)^74a<(%v)9LI$exgk*~+=pd5m<zR)`4;crL%ZtTH-jXiTdkCV%C{o-6M=3%>qe};IVMTF=!%sp)C?UUg*`0KPc"
    b"#6NFG{Vx7}e>k+uSE7lMJ%kR-aQlUeWi^dat-aa;PlCmaP~PUR@Ki^tqtSbU+Zz)6^WnK|4xo$SC#(iV8-x8!Fth=j%~LC{y0o~#"
    b"dqF57zofAZ3cst$4!U#+YTqRNZKCrjnpx=M1=^iE*6tjce+y~5M0NZww@{<1_DW6eo~HPM14;FYz$`=T7M$<2bik#;dEvmr0_1ql"
    b"m2NOKEgXNei>V7s@e}=J8|V^hG_`epd~BUZ{?=jW#)MT16m`T8yadUwfhRyx1%4IQ!Pz-Fw6NA|Oyy_06VD-EjC=g`F1WtIzb7DE"
    b"G6Eil^x|T+j6mjqA0{x0b&^1vF0S1ia0o<OxHF3Kox606R&BA}*xOr3vS=@E9eham2*(u6>54$Y8ZaK>x2F2mQr~vexAsG-*Ui1w"
    b"V!KtV8Li;MCtES$!1f8YcXr!>4hJ9R!?DKUIIqX_JVhzE!mT704M%=`%eVAa>!680cj^rca6m}B*HT{_HTe}-SNfWT-_+nYGw|!}"
    b"gZ<yHz0o(St>uGii~OwzZ(pnL-yV(+qgIQ^;L-bj3J4W>cQnA8hif7bliR?#nM8#oNLG43NL9Lv(v>v2;<+S<<|3$kNoQa@Q$rDu"
    b")bX65gtIC#b#&b-s=`mPLwB-eZyv`{fXO$aswmD+1i?uiELZ~=#hY*<yQO}dtY*t#AwwL|`LY^Q%oQ@(&w#-jYym`meFrSzUobEc"
    b"g_C>_oFYJ@@9$pHfpNHsm#8(%0CQ)Q`vBQT0h6B;&OMPbio>6ocrtXegb^IbbMl*<`K`AR#yG_9e2ksHKS?dZYsw#G!8~5yEax<_"
    b"V|wK9qnzdFsajq*3nQ(H`u!TDgb(~>#ajsP4ryK<UHUulc`01f7!xP;t&b-ue*5|cO@6c~Fj5wzXW`9iHnU(e0h6&JYDIB<mk;Z9"
    b"03X`#fJ!qdy8!~-SX+Zyc|ZL2^w1hVVg>=#(p~H%Pl`_cBMvgb;S}CuL>!DwO3$3Tz*DDxGUo1T5`?(lP?AWG`3S_tSTGWFWUW~H"
    b"qjjN?rp&{8cVVHc?zUW5susiJbpt;M=b<80sDxWLOgyOZFqQ10i-XWv#+FW0{3Y&!IG3oL4KdH89mW%_JzNCZu5?40rr(E0*6U+="
    b"VL&9@n>gA}0i+o-pF@9|@F#^DK&~b}y3K$jvRH|ET857LC0SGUex;2D-O`|RQLI2K^;nD$%TQ>&R4Ju3VjBoTDKaq=iDC6Ua0=4T"
    b"Ta<vhudNbULiw|Dde%+?00yTA@x%)Zo5_R)_v;FJAWxP<(ileL(2Zz*2Y^e|{BS|GDj6KW#ENsE)l^8$ME8ANwbp&#RNse~V`3(f"
    b"Eu>K7t$TaxT6aObB7+Y58h;D?PnQHyFex|#(QFpWl2_$tSI?du_1<(Zjz`Yn+3B19TQuV%0GfPwfW;Fj?EpP^gv51V)lno7@|FBG"
    b")_yTCAvr<Sc0~zD;@8;tWe7Yv2*qo2cXV#~z`~k3D-2JtBMF}ikOUl!HN}SsE2w@E%cg!2<CRpGJPp53jvoGP()|NVc3#`W2PzUi"
    b"lN+vxn>1-eq8$&FaRt9W`$<_Pyn`d{#GkJUj1bd-FNDE|xSKcEJY_IIYT(>(LEb8gNt>LC<ARxH9POp*QWW0DS<_O!2q|4()~-ZS"
    b"EK({_{yR;paiyG1xkrX!YqDi&Yr}@Sy~ME6_=UmYw-m(71lkppzS7KK0hdtSo9QeJKm~2U!DOvv;OV74JJ0Ek3m=!Y25!SUY4bLI"
    b"+^hj}%1ipsmk2~}DQSolS27?9PDaueFkThBe;|!ixS$k}SVR?=%bqZ{$j~J!OPMxo(j)?i%em+V{s4+1>{%(39;wxMxv==$cq!Cm"
    b"!b}-0sRy<e+=UN@^m61PM6O2*d!L<j`=^8eK=Lwpz;k&elgQvlDB1{h#8fEE$V@>IVj)%&AXp~6$Ct*DyfU;V$v{!vAN`79=IlFd"
    b"P}!n#Q?D(Qv%j_RmTc6O=gp)Vc=;1&5{+DN=VBZQyd+}jA$LJFbtqM7T%~r3JE3@@^~^ezY?^snTNRA5nzJn0x}cNNlgpCt4OvV?"
    b"vlE?O#=Mam=BGxKAJtni_8j`M`HnH&xt%B1?n5x2m`d(Ek^=2x!6%p3Y+Xbjc#;_D(23fZuq7A{>}60*B3G(#*49JU*8>DBo(uXm"
    b"n3u5Jt@}Vae%TV$!w4*C`*a@7C5$8+aV<9p6EVI20nT)`IEXOo;bL)H;%{>pvNyf1a7;jdlGs9?oE`O!x5yY0Sz1f--ssjdu|~b&"
    b"$U5(ifa;%CtU2BopmEbIu}0u{dD1HK9#+G`ycH+_HQ44_SeuEK@$MOV!uE#DF_B?WBg1)&?eq3`a{z^qzMD68cD|e2gdFHDdk?F2"
    b"1OGLp$sTcHXdxhhCo+M+MDzgE3ncm*jKw1+R%&Td1%<Xo=17Y_81JPvLcAwFUoW5-e}2#Gy<Q+;__@T`jVLxzsnH@)lK;UFg4zTA"
    b"4NPjIS)+gGH_iM`#cJt#4E#V*ss;bm6HrYoN<Z;edq*|Y;#5!#>24;B8B}t-^a|YGk&ni07(Lzv{=Ie&y9i^2xA9Fdr7LWKme%&R"
    b")ucDb3qB@MRCO<MeD#pLx=-Dvk|B#&{!AbwLa2&$%_*62UN0Z8(N--t^D^h9d&IPK`)o*1dH_<?s&QNy%w}iFj+UA*KlS}gEXQoK"
    b"fV&m-PhPW_<$zmlaa<SSl>7jX8jZ%2@Ed&Pq{U-QHSoYu9WWeD1JgaIG3-I7>dpOvA(+kV5$?3{pH|)|V8+BKnoTi^eKm@D&ccX#"
    b"rHAe9ec0KL{D*L4d%InJUNCU8S8Y<-;Xiw|+~WBTuvtKLm_dx)S#OwYL@`)249kg<g}C2n?$BTWVZ<29h-iB_F#19<%$SkR$;pA_"
    b"8xINW$=%xab7mzO1hkGJH+N`b)%PpVw))*@G+|@IQ)|n5C>!OnE~SJt&v8RgtT95E=YVAedn`SKMk^g7EH~y%((gKH1%U*$bNd3v"
    b"fWWQ&cCs(iy=&3WC--9ssUBf|V>idc8Qs8}Elg0&<O*pVLT_ZZ7xHZn6362Q%KJmz+pj4?^7Q^KHLyeVJto_{B@k_})ja^wVypp*"
    b"jT3|@TF;*)*aB+9iHKayw(Q7Wju(BZAMIV-+?WM$ubFXurc*2nV(Ox05!SAWn@ylb&Asv^mCsUH5Q}ldfO=b2gjgs5AcE#l$7`+l"
    b"_0z@2TJiDv;$-HE=WcdPr~zWS4a=|(P`F_3rbX70XnO?Zs3NzOU7%~d^z~Dv$9n1Uy3&Y*$lKs@Kjw$=Q;WniQ)*+*9fV%rsVJTY"
    b"r>kDi_9Q`&C_SM(j?|;^Q`3&@QnruYjXR(FXyr*;JM%tV-jFR_eXk*b5IN?}0cfi~Z3sf!+RNJ~vMJ2#bU>?!BjW}N5X-DpKcLmT"
    b"{<K<+1Li{3)w;dA1cvFVBEGz=Ctn*Boq-p_sDm69pgm976YR6FCS&d7YxG&T=$Doss-q7@j?$kHUw#=ZXMRbgFZ$bG|5^Gp?~%Ep"
    b"5E{q?3}1@eR~QqDBbC@`fyfVU{blr6vVm0B9`<)?=@Nj%D67Evf$YiNZY@`kTSb0peBC+f4!%mg=W8eQ3@+I(-h_0^ffqK{p>JJa"
    b"I^KFMBO5MOun;LXb1h3lDP4iA-8xDaoSro)8s$cjM^j@J$hY8q;^7<<Zyo-{pR*sCQB=);Zj5>5Zpw~<Yf7*zpHl)o^)Y`?F$`6L"
    b"Epl_qBxe3&A6S3i!OVvFLNU5l`Z-eZ5~u)9#Sbfg<yZfV|E4FynT6NRO%S71EE?urrC+=8l5M>6J1KnAS^1Ll9>K#v0Emw!#rccp"
    b"j90;I;#{wSboa(E#|~!7wqJeaKc1r}_m{Q^uHuk>1u(W_zf5ljjDr_?A=LZ&!~xO1H|jZG_fL<`zLvEoKG6H{F;&l<qJpz6!x1}+"
    b")$PJ@@v0`bU_B{`?!D=`#nf7a)ec^2xwFjV^DUrro3k672-C}B&50kTU!q%w-9LSEhSy}0%&@-%r#KfW-ah_fePNv+zP3Efj%FQL"
    b"uY=`uHGd#V^aaH@!Z%Rtz&gJ;K8HQb&e$(c(lcr_`TDFoIC9PhXXr7|c^+GDzSe&M+>Z3=?!E6H^-d3a9a6DSBtK}`d-P_0jLDxq"
    b"{t^YK2Ea5r^Z6>K<jn^BiUvJRQm9v7cL%4~D^7hR)47vX79tRg4F`I9c53y$`S|nU#i;xGxF?Lk*+1tC>2!p_`Y;)@B+0V?=Ehwq"
    b"n!R>bL>&=q>Hui|k)<-PzyhhvEa&~RB<?lGwh*!TDptR7Xo(au+o+4cq%;;Lr4f<(GL+xw0@SXFL>GAZyP5~E_i2a+mdGH{!C0de"
    b"YxHio+uUiwuLk@&KRl`Lweelcg+5T~1^nT`)ZjJy@VsvgN4qs(>*Lj!?zPwSLfvxDLeHI9;mQ)eNGsoZHyWJ}0V=J`9j^Wq=Xl{p"
    b"*5Tl=Vtw!4x<Sl-)rRL*PBS|&D#Y{<%^a6de2K#a;BVUS=4AgX>#kM>IS&M)uYwSs-(q3BF~4=^KdfAIUKr0p{$}fOA4pLwG}P>l"
    b"fQJ4LOA+V?`TOa0=k=if_T8vr-TQcf+Og-D77eeiU%dDL<G+rx7m2`P920CEYKK9?$;?kL?eR5+4}m78*Tvyxrf^Jmj6)hbC%aSD"
    b"x}lA1yjm{9d3tEbuvB1`W;47>pst*EPhr2l)&`n8n%4}^9F73T!BIN~*zxs~<Ffdm$111^1_<`&&Gt^aO;Lg99Uh4C-TloIA(A40"
    b"7WmT+T3R4mGoEx{`B+)pvC*@<v95M@mT~p%F<#uGLx($g=%DxjUmiRA=2Xj5EyX{w4=wtOe5k%b6`;HeNwa2Lu)4tOooO(eb!;?Q"
    b"q9z+H(PRk~Hv1Z3q}kVjGn5?gRFa{i??lH&W1;kx6MI3dsXT3LRJB$txdX&>Ff13iX`I^oCqTXKo*r5h$D(&^0VDix7M)eE`=d7("
    b"r{B;S1?;kN(3U*(1J1#I{)(MkjCw~KbY}sRSujO_YvYFB*pm~DdH|Z}U9-AAZ)`xJO|07GP*7|N8xNpAUv!WAZ~7m9wobaEk3SFk"
    b"y<<DwD(sH4LHG1+FK38ZWZYMy6~h%6NZklS*m(JfM%!BsQQ}fvOClvIuSdRidW8jf5tX5D|Ih#V-~O{@9lks35BmePmXZsDl?l=L"
    b"0?&zZ1`|bVtWilH{n@7e_J90m4O@Dr)^Y#sX}T%)uUy;K-qTHCno5d^WR;G4hog%@ubgT}viKXfM2w=oRH`+(TB)+@0Pkl4O%WUF"
    b"x$`?W=0*<bdx>7anGsBuH=RZu9sKDqL-mzHlVa*<d~TrT3~MiMfE%7;th}@ws`sOC0L_XK=|!u^A&#<;L?X)&STC&I#2X3zk1%%t"
    b"L}9}*WIo|)i5LSrbZ6XXH__KeOjd3W8C9%~i8*4H?env*djsq2%^Qg=%kcVo=ChRW30)+L(cWn`TaAq9qjlpc+CIH!lB~Kb2(-fU"
    b"?#1E7slIFR>@$e$W}QxGFvgX17b0w0vysLR*`q9V708jHIO#6G=^wu9!z3TR>ki(2{2A))i7uB5f$nHT6ZqQ=PG%^TPZ`_tSZ=Q&"
    b"Bv2bop@BgaI-q|OJZg%F-0pvH$k&^+8sea6?6vAU`}TTr*+@5yG57u4)#lF7Vf^vuQLleG66-wBj?zM4PoWqpW{O)C$3DtuLV7wN"
    b"LG9?{&nMl%fR+z7F`tJ;kc%dwo<=Ub=U&s9?!u2g{@<vgirJi%OaXM!f_uZrR0KMYFHmJCfqOj<<7ME*8z7lh`Uzx%)!HpWHVq0="
    b"pzg)62W-`#cMdb&OVJ^m(}lajTqqmkS|OIF8y-@adKt5K=`T1R8aDd-H%H+V^#(c9`QNd{lfnBQ$j2OEPPR(fzaO33=+198e*ZRm"
    b"-<+QfM%HN1O`7x{&_$h=l498YmR2YJcy*n-Wm1cK*um_M7)88R6PvoG$McJew~p4vI-YvXEW94{x?h3ppm59Q;U@~=Pnd(9^c-k`"
    b"Gw&obJzQdHp!aUX##$Xa-BGO)<zMD%J^X5R9%Tan8(@sVPELF2^Obpzy2PcLTW?YZdQBYx)9y!0O?(#O`}!V!5?*8~qoTHCzZ#HU"
    b";7hVzq&Qv_A^V_cSxRM%HhR9$Vn0O|xu8xF$00eC0p_E=f#XJ`q~z2naD;kO3^OYk?c_*CST|?3p6E(OidlvWy$1*-kJpD{ImG`l"
    b"pUqd?&;qu_$Da@3+_X-6XVzQzPxxve>g0;;Ppbe3YPUB;%Qoxd|BhE`Vz0LjnpV3-580i1znJGr0q5BJx=5mC!X68+GDi9~>O+Ni"
    b"0<ApBdFF^CDBsAZhJLA4+u3ht)VplfXJ`=^QOp%iPnU5iq5%?83Wv-=bb#|)!kuTdB}N_8Rl9RIqOl&DsI^3W#tNhZwL0=AN?chB"
    b"4yg{=n(Qg<guoJ9UgCRrVfi$(j(Tha$q!MneRM%wTmSTZe}rt>Q;VTX0HV*6#&nk=Eefs1AsiFo%#E34ms*WYC#BVHiD^OHQ1h~1"
    b"Z#3%b=0!v~^<26E&0R1xTP;ju%=4v5a=%WpRD!8FHQA{s*yFrQY&=pv{^FY&aB04Zi}?k}Dp7Dt8DVjNxOm}o8hC*}n?b#RGqlX_"
    b"g5}3ws@5oS192;YHz?cWzj#1#4S!g<Gt$;q3&yNC^@@cS-oW@M;;0FIutpipoTO=c6%`CsjdvMfJQW^wCuat5kOx+CuSF!O-2#fa"
    b"1m=BPr&6djo(k->H(f8gzEj<8wyY2D{sPc;_N(oh1z$@XiMU+M(da$S>L8P{!NlL>3`(?fk`gv`+ZP0rC)x52&=VJ_k{C>R;a+1D"
    b"X3l|?i(xV43b(Vn9cBYBh2DMq=TUFniIQF4^eIfi+mrL28Wem@qutnLZGEGnRQT~~{(-zYgn%b!re?r2&&%``k~eW&Zk2Vk@IY?r"
    b"+znW7YU+NYb59}C6btVHjT@uSrJ)014N@zwZ%-)EvCQ~CaR0}fT>=Q?I_aHW48;wt#ICao>*Va{<9|IS<f?CsT#Y<Vl_E>ef>>~S"
    b"$M9_&K8WT8GoiTYdc8hrObl*%BVrMg!->IAG#c&Qoqd)_;GKS9_4$-O8y*~aN>zD@W!`LU1TF_Z(9oT))#BwNMpy@8ziG}97B+c|"
    b"7|%S9oTw#O&$1WR60*fnxB?kzi!U6v>WLi)m7LI9Z<aN~$N+jJkYGr?{xSt94}^)cfBP^0tM#}4^53kvdly`<Kx7dIizUzEaCH|2"
    b"7@3a3$`QAi;)k=yOD3ZQN4;wIe}Q)YH}uViV_0kV<ImoWyTD6Xj5jQwo?Ewg)h&O%*%5c;>OmW?$k+8vJFC!+#|3Wa>ANH)F(u4;"
    b"y{*${0qKcbO>`>IF9D2d#pf59Gx@G@tjMZ)(v>V<C}OpX*e_8LFN1(bKJ6Y`M}Pb4zjWctx5KrBYmJ;Gv>O`i9_=q!>ls>8T&HwA"
    b"@MMi<BQ0)0X>vIEgt?*epR{ceAe;`@z96_G<eep?9HoW*xi|6a{$|v$K(mo1giIYbfR`nP`(=f-`^>e%MhGcp0x7*a_9TcYAA~uv"
    b"AVq}oN_j}%$8MyJTiQaT=BP?uLOGB&Wav`RHdjg%!$>SeAGs^C>q*~Ye_33A>0Ubt3~8)moPX}Vw>z1x8Al3+F!0h~<X#9A1LzF~"
    b"X9E+$Aj7p6S3mp8tUKy;wQVxR+!>qbt+?RRn*5x*Zl*a50Ara{8;z~*#gQQ8Cur>ijFkBK=J?}(J$wgJ(YDn)9SuJIjQakMKOes9"
    b"o<A+PeVR&0_6U;!z3&Z%{j<}x_idVa44QKBM3Gkk2KkKRBt-$Ww8Zd&9W>VV(M+y75AQL%*D{*o&yxN8-NEydgXcrNcWC-+U;apS"
    b"f4Z_Re<bkm?MKnTPv6b$^k5PrSefxn^S2d&z%xbBT@sD^avZ8tX0@4Tms?G&c(uVU6l6!(mKEbH(?$#rO2kS`t43Oaxi9j5S}N_f"
    b"QGen;Q1z|42MEC7^zEu$HeBU#G8CjQt(~2`;cH+qiyR!&fU*=BZFi@dXTc~-$G*=a*n~c139>>i&OhWx%QMG+K=aN(8NR`94D2O5"
    b"peq(#lwirU*D@I#D)Irxv4CT}y+F0dj{;EDaWDe0<NO5A2<A_QJz>TYIAsw=akOAzkg_N*cxez%E*wCw)>u-Y%0`<Q!(c)j0@TFj"
    b"x~jzNq2AotZ+Uipx0F@HIxB>vXNK<Vv<T*>>eg6x+iTZ%8in1=H<r*ZveUh!8}Z>8h^M38DN?o~*yh#wCOrnehnB<GR_GqCLpS#o"
    b"UYt;GF&f0Xvq91;Rg63&<<)rg#+@x4;OydXz6R3k<Fh|sfXq!7crvS{g0b-OflF5mmDe-n6w$$0XSbofreVC{KeLA4o{rwZ)b;;-"
    b"(JL6p25q64#KMi10T9SFO`^SpFa<vE4o3anF&c>-0{1@r^=-$P{tfeKu4$NZ8Fmjx{Wl2;;q>NZ+7dWLReH)0qWkuV=~>fy@A%F3"
    b"yWTexM{M1A&9MbY;(Ei8qvG&?)jvHNu50JiBI5!bcG}z3s9+d+0E>dZyBDK(z_gH!Wa^Yo>^;&u6}cY6gakdjR8v{UiYbPq6{Y}K"
    b"1bvk>Vx3zcMX&?RNfl$(C~>0L+BLSFa=pEc(M!%&dra_Y&nLzWxqQkl5E(L}ZOTgW1I;MnEX}cTPXFhTr3Lg!(S*x`_Rf`6Krm?K"
    b"vOpE~SUGz{hDH)dP&TS(F8WhT2s1>|Ae?e*`y|!vYO#df3NIDXoT4x|8&N2o{B}%7B?Apbrn+p2MdaTF;Ywrz%yr?)VHWd>buzJd"
    b"(EVM2FU}!ujFn(~ku(0>7wD~)Z8ZUUU$FbqHiEE>sY?<3tjWJEdr--Cw35?BISHTGO=TE-4%FuG<IhJuGIUec);S1^87epPZ&Xz@"
    b"2Nm{DnF1l@1R11#!~IS{Xo+BbkvM}cqL06LAAgzP#T!tcrMrp@_m}MaNzBf76kLxX`6yTV70Xf1>@Ypn6mQ!6uu{KepP6X>qfNJ;"
    b"AR~JA0h?UdOo$KY_6i55CcZ+Q6TSrXhW%49VBRZCDAtt9-#F{Bk=Y+{V3l+>s7yPk5GOT{HvoeATtp<}_V)n98$hNNp&2LL{`d=B"
    b"_D)<lW@eb+agI)3-C=@%G$Ha{IFEYkmddFlBB`8*jA6g0^P?j7xpuK>lK<IfpB;zp#KP2bBBKtmeXltW2g-(w1elTI{wAD>(F@N("
    b"6~+laMjjUYu-7vsUBX`6)%PXqS$ZPfl=!1<X%Z%_(%F#G?NqGyC^(AmNn&hD^8#h_<?KW{<ruFtBjo!AY|JVq*G}RAfKve=<-C<E"
    b"aHz)6OpBHISaY7n^EpXPonK5kNgFJBLD8qZrT+){Q~xGM^uisVW9==)ko;pPSz*#Y5`Y7%i5`nyZ0!*Me<?FFiIht*oGE1KYSkX<"
    b"wc1|3yQuV-m42~@XD8>!J!BW57CNF<tMFy#&6_tOq%S}fF2(3#>#ktu%$e9w!b|UmRS>WB)s!MXr^Jl>@52>eYGC>gX?=ozxKZ@+"
    b"-<O!w6)3<8#8T{0YroyjC?NkH&egdg?Q+Z(vjk`8W0o%1rhpsBrfuoDtj`a>fK_wnA1rU?V@$JPX%Lyny_ZTt)A*CZqLIQgSd=o#"
    b"0;rZl6E=&4P_RlwJj5E%xw2X;qTtrxMA8!_pJhm;(3?UxQBw+-FA_Y$18A0x5hHhG?IA5V@#J7)vV=62>=pdJ@gHPr_lo6Lud6wD"
    b"f*+awopqkjGFr`*)7@067ousgHh+!)pz_&o(m}vl+7`3mdJb3}t~fcR@;(;FGo^wDBxidfOQevqGY3Qhdef7@SjXRd4iuu3oRmtg"
    b"TYfH5b>DYSN0zxcG|iKo<@Gx<?W~X^^QDz(h<iCF6D4)tMAMO_o$N?)0L0K+&2<|(Ha5%MFd3<It)ecUUX#N*EhoD;0ET&Zv4M!?"
    b"-nk?`z@Cl$^*zWQX8I-&PuHv}b_MaNWJ^zyVx@r42v{$(x>4I&c=?*g4d{JBq77$~|BuiC&6qgnYlP>rJDaU;IiQ4w9G|)<=8pVC"
    b"v`OdzbPh8Y#<7S4Vj@zJj%c0qnW6T2|4A*CI&JdNh<YaW%|Sv748>UIIc4uGt<iv`$eAFV2@jo1IM+;;oSTpTs`cqW>gJ4&n8ft&"
    b"DEp)wm^M>%{RWI?@}d(sp-J9GP83cQVe>VA3aeAMCOPdE$d)<pFu`Z!Q<6@==v#4!#=um1tfr5A5)3hYFh)h1SbyptenL;On~z&W"
    b"j{2Ii4P&a1=r))K=)hyq`7;3|d4jW2?r0X*{`d=E&YY_kUcTh8YwJ+!DfD_8#nP^0e|H=s$2Ey#AO}zcAB|i-afl@;jOptnz#ubK"
    b"jC$qX0R@w<MRbx5Yw9WdL?^MVqLFflAQ{^tdrnzmijbIqI0yU>T07d+?_&z`jxFImaNM~p*&_n@r{Nh5@dcMDUuF1r*}c3F<HcMx"
    b"Uu{cy0TG3g60vffUuM)Z`0&ymW0*T9Nsipn%{Fpth{OgQAo@zSX{^3ck2D}jie^eh%ia?>2i3{yb`h5tIJ&8!vJ<VlVKzZdcHGzt"
    b"0%1XlaqqvwnT0-wlVE<`u~*CK)?S`wN|TXCYAyY_2!n(MnS8{V39|9CMgz04)`jti+AQL<)&4TPK{wl6e^`6JncY#s3-v%J&_dES"
    b")kCC<AgKP#D!pl!*Kf6~bjO*Hc`P_t4oEv8P*tN8Yf!n6ou2nTfuQNmNRFJjnhbWv;REjJM?ap2n3`zmuOg{B#l096Su5Lp;39wz"
    b"gYk0@I-Ob-#%-0l3m2wit5L0$VPO`lAhymQ&->Ot=(a&Rq(dJL6mEDGFD*EOEhJbXfEDMJLyZ3T3tA6hJgEw0|AvzjZ+I;a6UMRc"
    b"Or8j7&UJd?oPfuX(wv$6IA%;kQB+(lhz!Ov>n@gS1n152<G;bUEhsgEeW71JFd}F;fFboeo2fKY3=GA~E6I!t=mvUVIdeax%<p1E"
    b"9(C6*VJj6eybg^yGw5<w|4Z>=()*|IFu+70Ymb7%n=pt2V%1an@RemAOLUVn4kLGog8V1Dei_Ha8@(w$DaL`3U+t4WWXeifM@C2r"
    b"9*41NN-&uVrUqqkC<WecY)b4vU<v`ZO4_uD7GQ>dV+$uzVS-bSCJZkza9c2i-RE1?8~;Hbzt9@|`i-rP@M0CC5{e*-F#~>)KDzUd"
    b"ZAN{%7mzrVoP-$!mI~_}O=5Ss1lmNaMnUi}9XWypE>l`^z;t|JO+ugV*#sdb1BmX4p;%nYua#_EAxvVnSmEqd%!8)<q%uOtx*Rc4"
    b"b}Y3;gi2z9<Z~|U*m+nmz+cJS74BzKK;^xC!p*8SkqY9u2n+{|X$9RWsk^{(YC{{_HMO()hx$JH1oZj!oFAIPnjBX8&|Hu~8>v+t"
    b"j0I?YX`OVxao&9Gy#9978y4v<6FIp=k*)9)bK{t9t!Ke4FmcwNbrOWB^^##>7jP~B+H*#dRFU~K)LB)uctYH-l62+}KNR>A+6n|N"
    b"hrLT*{~%wrNRFa)HPm&G6W!ea0?dMOm7j^$kZeqXYal33>c)HLhkq7B#yLWCM%FTePG5){nU4JuM}KK^gZ5QX19Cq>1H*cofCJOF"
    b"i2M}@p|EilD`07{^?I8^wr(eWxrSG6oYfqcl9jDkipl-TfBZBS7x$1Hx5neX%;9iT6p)WuiLYqmy>v13HeHwN$==eq{wanr9?1Q{"
    b"gpJD9?+;b-*X<K|Vhc6@8xd?bUM(n!Eii{4|MiJIvv41AhVc4S^`&t4FlIv86z&Qj#n_7x;KfXnQbYjyLq|PM&~n4U9{ZB8SuO>0"
    b"zXl|r457eO{sP=2t3Jtb++SMBuQbt^$~m|^Xj3A!F=fB|?x9xy?xEhcQ8g<E-m%_%U2ilTKs<+cRZdKQr0f+*X#}6+Ag_rvQI)~*"
    b"7UZNADlMV*8P`HP9}TRC(d)#(bow3c(c6o@GwPr82F~!Xd)zC4nz;s7)}rgn(?F)-6F@b3sF106cttv86L!(<HJy=%$KBzuk7uQD"
    b"Kf$Z){_Ea1e1UDc#Talk5uGZ#t4R|4w`!e7;dSKR!dXvYqfx5EFa#BKm5s`=>RRoX*;I1(gh3V0=JNL1NB+ZzcW^@9ny5mYTc|Iq"
    b"rtnpyoe>z@5*P~z`CZM<BBN8mb?fL@NN3x6<V)EbAxp8oU}r<@=xm4^pJ3&tS1Y#9O1e{oP<WOg`p8pq;@<_HZ(qH%t!?#?b0f=F"
    b"MRrknOHc3*2Zt868%DQyE;A3v$$C-Y`cOd=+|XP4%h-Ni(wiiKSETj5s_1X<xPY^KT@QqHmdP+uIC6m($Tw)gs1YCWBo|okR}v`{"
    b"jWbj%_l+=<gvl&o=8#7Rq|Hx3Or&2ZpspjJzX^|?AWeTS+PI$Pp(c;lKT({%wCt_qdAyoVg9j0>dm|b+HD!P6M*{SjXyCJ}pSHvk"
    b"1`QAJ%5H$N%hvMazb`Rmqhur`e#iDE^iUWJX`RnyPID_yMSy+6WYIy<3)&UfP2NlxbB1qZI@XVB`hUvlA*NK-`r(kZo&y+@$Cu>H"
    b"q#TeJ0&R~MAz&%8V1N7Tzc8n+L_0chU=K~<(DCP9_GSS;#VOLV+<G6`|Lce@F4akf+gch&dGt!?Cux7P0WfQ%$qdT#mrJ2tTDy8?"
    b"f&-D$U=f9Q@2}}Xkyr@R5@@+J4wje&z`f-a``gd|N|_B{Tc%aL#!4h;{s(ehsi$3Aiu;FIU1GFoLHkk+Qvi%%5TjAr1XjddL?8cq"
    b"Y~7LK`M~0gGqELarHON#1XEriV1{{)a`s;i8Pphi+A`9<hz$KnH<XiT=~qxJK}L}QA-qT8h3?@FG(m^PCZ}!6uF`m&p}0ah^BZX5"
    b"rxMuTg?37f9XcK9$2?%|9mr;L&v(c__0vvuOTiW9j?&t(Bdi^j^sP=;C5CfSPG=K>r))Y@XL0X(Gnck*@lb$wN$-Cx(iU#dgi>sD"
    b"n1A=MJB2-)gS@}`%uQ=#2#w)Kv+=3C0BR5a|Av;Vtd>Yg!bY(Vh=~;9<YoxMR<A-5FyAoN9>keQ0Wm+jIslR7C%^}Jl>666;bJ@`"
    b"<@b$<KGJOcVkx;TPgF$7@khw2C9KgL9X9dD$=7qB>-kb<=z;d>1VX?SR0&nY6+pO3SlTMtXWsc<qNbNNy?HmdYc0I9rSh%34b0li"
    b"0(PxEh=NyS51w5!Nu|2802i1!e|a8yA?k@>b@&`49f~;h{JaE13iM_+9|b1Ow5mDQy1%#cf#PV9(-GTabCc8b{Rn4i$hjfE_LsWT"
    b"r6}m|<pA`9^oohUuKB)tk9*PaAA)!Z#4%6fXqE?}oHeE}l=NIsgt`eAbP#a2pRECmF)ipz3XaSic&O4P$@7Ev@gb%w3_ReWwqidD"
    b"45nW|NKys1_G%BU{he$PnJch`39_5}wM>CE$pU3RBNt%!(iA>5Ruv(d;u9&)yCDxkOU!}6qBaTc_Rzsp4oSM3qCi=y$+yAs-D;f7"
    b"9<h>A^Hj0=fCe6#1=4f8v=Pi@toz~lan)X*Y3AwPro*|+WavH-hfel5iK3+ia*m6`$`xO9=4Ly}iTYMgA|2J6Yv4T*;cYfvA0A50"
    b"h*8B1R>CS(%<p#EJ;4|>q@Ivs8{dlSwN+=3GM4lx|KzJ(5TaWt9#OSym@n!&KNVI{u8bL=n;KBDeQ32rIt(qsX{(hNeaZ}p`XuUT"
    b"6XpsBaV^A<hBxL06=idy44G)Dhe~AoQgVCG&_x<D#(ZM@fo;R*8fS9z=XkJ1@!$UXf90NCYz$(H1aQbg`AhF6x!Dmf%&ttr`#G|r"
    b">At{R#XiR91th=(UJ?(o$2#7!a_O8yT^rHRu#(aYKyrAq94j4hKMmbMPaSU12$!REM_EP=dStQ(Je7A-qI;_KeLM|s*`H*!3?r1M"
    b"H|v`YVwAq3c`5WsYZuSd{$ya>y7Lv#)`^ed!RWOA5l55O^B8y_SJqBUgXAN5M5@a}nwm7B7a{Tlnj^2}E%634M%x0sdW$g`oJ8hd"
    b"mt!FTu8%oN?zJ$YqwIFY2tV_5;4CppItXUt{FjQ3@fTG{ZBgyQl_!?@A-1`aQI9mV!jku4^Z|7uo7(YH_SouTwJZr+E<40n>=HT%"
    b"m$^pwNr<GiHuqWRlpvPk><M;JBg!{;M+)S;I-+l-C9cA<!$X3#aM8n?1KY7nnK4C47S}XKnHl~4O#q@g0?PKA`zenASP0}GI{I*+"
    b"PtH8NcY`$7NL`Vv-$p!araIs_iOK?u?qttbyg3|ho|aGG7Ap5(J)ctTC84i={7hJ03YF$(2n?r0_u>1DZTCJav**uegO9(&zPtMD"
    b"C+kNnihArHdE)Z4!J>yW()^C8&Y3%fi5v(o*uRL|)PxUiF-I9fS{E7arX<Z&D;W#KHM1lQ8YxjSH`L)j`E}f>-x-JDOmvFQ4Lioz"
    b"VTpaNT`mh>hNK7(co3|CLGHjYzLQPoZZ6x|SL}`jtqC72Rwoors<0bI7ne#pFb$@M?cno7f9}KYZSsaGgeV4hY4Z}<R~7j{4kdZA"
    b"@ZiTfmR44r`qa9U1(Cc%U^#1zAL$7O)A9s<8DSRs?|Xx{n8a8MO-<^&_ub?E(Z`>aF^sujF4_GTbS2Zu00R%s4wSJjFsZ1Y>YsEE"
    b"E7o1)1}r_vyvko#-J?Uz6o~z_^HfR+lA|(QGGh7Te|q=Pxs^J}))bcU|1f2$8P_lU!P6d(JV95($hzD>F1RX$H$`t_WY1u06YSzK"
    b"iLRPLN!EZURlHCNNq>q67SL4mkEYI*f3gyzsWM*fEJD0Fsan!FnT*tRQ=2Gls$jHd@@|Pjfsn{!KAw3t^3i4r`I9nUWE~$)^OG2*"
    b"Si1ZP##<3o>m|ltYLPd&;mhGWr3V#uUP3QAPK4!b5`r^rpKEsQcR!O34NaJ`PNT><RYuRL>?9NF!(^bs)-G$;_ruCx`PJU-VwpA("
    b"b>oCvq)u_7`rVzpjP{B{GJNa`+)|2t=GN&)H&ONHnC-{_kk;S+`p?pJeB#H#e<5ZMpQQ+_gen_Wj0Q1@rW=J#(!&+4iIkM`4V7Um"
    b"5;MrSNP<L#c-qlsL&?pYRYPy9-lMS+ynGkN%ag31-zSAV(--Pj8*%VWk_yCBx^+LuxNKoO;n-~Js-tOeF#jH{Qxp)#&DcchbrPh?"
    b"Op&>MY%8D^?;stE%Lt#uCTJLF|7>`acTJZwvBW;&c?8XnMR@T9Z*=KpUPC7RMiXO>nlfMdbL4jEZXcNiWm{CyJa!59(ANeI;kCC-"
    b"3d3Kcw-T8ta%C;tK=*|3nZSMg?@ON?oX|fHa6R%pn$H#HV&CMZDOc{qPch~eyTRqn^Y0a<X_Mt&69{x&*EAzlGxVCnr_!%5J1w5@"
    b"oKAe&Mt^#NgssAQM$4oZSp$mfL=<;r-Fo2l^r!TM@4!E;^>y=%pR9Yu#T-NGpyTnxBH}1q3dqB@ko(A9k`}ic`RrRk#Yv|0Cn{n="
    b"B?nac8Q-q{zs-Hya@$C<;Cp`sW+pr!TaZM6q(sT4<4_bOu}z6GN%^MMAV3lnVew{ylqGj}#D2v_>>r%-z7P98e{#NLGqb9I0#M+^"
    b"?%7#IbXx+d3RRg|S(#aRStHIyj%yYdAY3xwTxOn@AL`dMn+Z8W#o{DXV&#uqNk(S3?#4D~xB)+oE_szCkbc)08E4&fZivW)V4$8i"
    b"s<dQM2nbr4!$bUtYOcRU8LE^X8P^xGGrit*pM)O)Jotn3+vKi;PL0aRMsA4GiAH&3c4$tD^f2OQlQc2n=SL0@g-;tmMMOy-3sKZZ"
    b"Cp$95GvRZIUWXJZDkV1J{u0V7eM+BCMI&-C3-G@rbx5RBOui3<Nme5%RbMA=RgP@0l(g6>xge-HsIq8OoABHcLh>`hqbCw9M<0!%"
    b"sw=YV@~)AWsPxaLUvUa^bg#(da|%&x?D!7=dQ*G#3R|lvD1+iC%B>@6{JSRpp5xzH?e8>53K5|_6voe6+Rw`I@rM_nWnn*Ja8z>r"
    b"Tk3yI|KBkW?y`Ur%#xRZ^R<va)Inxp3E}i#bDB>1SEG|<bK~lyy4oRC<5=~1_%NSA-r8mc^G#<EBfF^Wg)Ae3#qlfi;15mvjb<Cy"
    b"@a3#d;W*^jkS2Ynd`{0`l313=5Lha1YG=*^MdGfqe5qJukY%@^ot*q0R>Grtxl|Hwx>!uH7Od!sW`b13h7|#fd9I1^<dS?V`gc|R"
    b"*)&!Ru_8yaa#A{0ffU)Bkm=~_ojFyL(<{uO4Y(@6bU9a#ldj5B+zz@(%+i&4<P3Dm7&dZ;upeyDgfCEJ%4t;d-~aRfh?8p*FoqML"
    b"!oYvZ9B`lDkg!n>|ImI52PBt=41Or9*f$&Q893s~V~-cUp<(gP9fUDu|6MZ$<x<0l#S{ix+k-YFmU-KxF&2+Wv|H=q=NR2`WQC~y"
    b"ZM8R@+hfbR`|hpTUDti<ZOQW(Y1*zPl~VcM`B5AURsd#M<EGO^e5_E;2rDRxLOWRhJt}PoV{C}H6ju(0IuaX@(`RHnZYg`HeElSf"
    b"W>dP&-6dNI(Fs9=38htHRq$>b(<zqRlR=R}dh5t8rF9CGC2%E`%}l{qyynezfLAkYRcRGr1EfOLHtLO7HmXHRP^vvG8llg9vE9kz"
    b"^cjD_?0xm7ZK4aVItOEDKu9-l+cS5LAyzh(XO21+MBc=(&%8(s;Ug3xT8tw>g|#Imh5f200LO-b1{Cm+X2E60iJNqFR)Y*J#~4fG"
    b"%$@N+|8p^SDSQVbcm8wahII(y*NOzTU_vY~64O#YxT;&Aq*8U(sI)J%`c<daI;~@lL2{6en+Sv<lcMWqL;OG5XJ^A_pMF90iY%Th"
    b"?fr_|Fj}=(q{3_I2NbOb_c?tZ(W5<H$BcPuEQHT+R(Nz^@0EE$Fj6bjqU13REwgyo!)@?vh}xUktZFb!YPfiwd6Rq1(L!H&ZH&pS"
    b"*euBZ05{>jxH4SKr=w8af|UYQv(Llt{_|L#A-x6KI4i0$mL;pUD1F0qnwhQ~_dqqSx;(%(V+Xl$Ze~cRr_--w({C`>F}=l0aSFZ!"
    b"zrDG(Yq+6_1Nl8?=29jd+FkfR8s|FB!IC&#UH&WC9%oB4g%2dh|1LXq3TOiGvSW(Qm0Nv=@f-kxyK*M}k~u(#21YKsV`g6zR_;o@"
    b"%>qV2bkWY?zgR&FeFu($^AmK&aK;`2TW>jI1hw9tp&kYt>UPB(RmbE85fcg`+0xz-JML1C!{pHi_}%E#<JaS?NGreJ$HVT?bNK1U"
    b"ER#6i#$sh8N9S~jIpa`2o;$tXbl#^Z7AeLkOyH~h(4PU!O)_IM;~dR{N^=L{H^D@)KmynC)tN<Cu^iwCX;S2P`sik41&Db_@Q%bp"
    b"R(4hOq`e*GJ286bK9dnk`Vwo#>@K@zx~}Z>(HT9{RZ$qzQ8iLhWvPWp=x%=#xnjVRA85mW{_h1Hu{7!*Xm#F5NexC#+oVx2DY&sR"
    b"x+gBlDbdB5_zF`4bAR1rbGBGXcDkzvJ~ioivq%wF@!?3kayp$Q_!<Co9rx98m`v5oYA>|aEEvu!4BZnPIFyfgns;KqRAa`Scc%{4"
    b"#QxVY;Z-77Y^#RCS7fZ1G@iI`?tA`h<UHFw&}HM3jx_v#Z}<+rYWqD^@hg6Uqbo68A#PHhGEU85&xyG3hh|BdmcV2Lb7H@+3ktO5"
    b"EI^R-GjdaTjnRe8W@C!TM3-0iJtN<T7?IB<^-g)JDsWAGyz`^GuwZ>kqgn`w6trj(UXnWM(D6gpmiS${04}~u!jml@eJG|r+K<Cw"
    b";EkcB!%bw{1G)ZsI9*IB8AOJXsZq}XMd_CH>+4Hp00ucIi$Un$y>HX$IAdWrU9vrGB2`^so7a4THwGK09REPNp+40L$4?zm2U+p}"
    b"V^uL(k->KT{HlWGlH_X0_`~%0R3eUzp3#HbOg=nb0G!^0MGPZIR9C}{|0Kq&U1^n0rv^%{c3RUK|NTGy7y1(!S~5jUiiZrEZ8B8A"
    b"j<|}p&vJY+_ayiNe6DhR-D-Y_O&7^kY}HkBR}a1U+I8Uy{SKX=n=lBLPJp$ZG@BiAOj4Zcaa0WS`sF#73OE-y&K3KA2)x(YnpxaC"
    b"%oiRmzU>!}_6~9v-}pOy2SKC)=xPe))pp^OX9gN}LBi%0mdZ{zU7|wW8*NvIC)lX_od>)j`R9L4)3bxy3t@$m4W=Qp-<ZX3Q09Q&"
    b"KktA5xyC}LQWNFK7i3oR<-~>oy-~(2<#IVq+KfyXE#*SiCdcM0Z|^tZ$t&(k1d}Fcu8so`a|{_ghsz5rR|UY$C3!#F8f5oa;Zlyw"
    b"FrN5S?s>awrn{~yBr~kyh+7l`G_?QV1xZ9<l9$N8$}jrB5m>F1wag0hHT#R(+?_%Hns>(h(O%{)_Sm}HD3fwzad`PlH==&z?1#<f"
    b"O!x~`Hj;rB4-+ApK55k|Z?2nIP<=I~xAWc+;H2Rrm0eiL0A7zHS)}SEu{LZ(5#yNDxCctcI#-n7>znxe&>5zNMx$AMQ#<`rK@nDs"
    b"#Famhjg@j%jAT7J8bNidb0aVJElQ2E!Mjdz%PG2!$KI4x718f*ck{<73BIDU47_lV{?P*Aq3`K`;Y5S^Nu?#2P@*U&@n@iBEypMl"
    b"$5`iB6spJoc+5m|EKWaB%;=9;^cA^2{U#9_rItyH%ZN--06#c2Oxv<-yu-ubDQcoiCFX-$X{pvaX_I(Ft_*{d+^id6HWMZeIs9Uu"
    b"a%|$S4wXcf3QGEvg+XgnPglmYtV30Bcm+7g6q09=l}*9Z_SU@(l)B^r5^~B_VTI`>e8M&>b?1~a_mM^{IHXwA;&c<|DFit4K%C+v"
    b"sU+(LArZvHmp`RK&u8GdSju8ueV+6mMdcofwcUE4NJ{v|^qz!Aw1E6f0|uGk|McYV>7{jaeed&BxM?5`?4bw9oIhu`te!KV1u<NP"
    b"(N*!wF)j^rC*3Wp<OobAWZ<8WjHZJD3!sAj3(9KE#^n{g%G&K+Kyvh+B^4h`R@r$5@$3+6v^@;Bob)q%46ORr*0YIau8w9`4|P_l"
    b"H)wrWh*5;H2NS2b7+z{xq+Ba^^`Sc&O(jb;M(G&Z*qcn}Wz&)tIPA~4;~p~4=S<O*)OUEvvd4)`urKKmJu%tuMf{z{jr2M=K4RT4"
    b"<WJH*@ED?;1~$m+(~SPQUa!N%po^iI1w*qA465=flE)d^H_TMtoA;!Qa@yau+|z*nWLJ(Z#xCYck)dd1*1=ucSllSc92%i<Hq4PK"
    b")n7sv^#J(t<!nlN+z7HH>cHv<^94^#2~&456X-J+*NBwZ`4G#fSr!>J;{&m4M|C39!1Be@5C=K&`6*6g(RR?~GUnVMgn2#yrjeD)"
    b"^+=}k`EmxQDg%`alR<>cVvu;L4N!&A{vj)nxc8DU93(bXB)^>4SOOF}p9&L3IERo7=DvH(<0>lD0U*os)L}-GzQ<sNRr-1hvAi%Q"
    b"P=b@lpu0dDHr1qN9!QwuA_^4+yoRpRkCM<@a25Y0&=M(uw+Gh+EkWB7YHZ=FfW}%#F!Lsi`dD_POpIBt+jO_bKxeCgavY6&UA5>2"
    b"%>nqIPw980RlEJ<V%dx%tBfutvdX^ugy98#lrDygF}l3zuN-X%GFkbrB8c4-LF|8hjeot`cU~vjSdlgsw$Y;_@2G}m-9CH0zrMa|"
    b"Mg|@(7Bl~Nf8W6>Ll5qJf67K@%@TZxmLqaBW$=R}Jl`rJ@ul#5GZvoDAli0&=-R`Aq_r?1lnl5?P2af(RI!|o5){Lun(QER5H`~H"
    b"_V!oh4f{dD>C7GE;~=}-v>KYz!@*)C)1r&}P~@d#mW!YtqawG@Qrz&h$$|m;<AoR3@~X#?K;M@FJLAx2@HWRz7b4rsO8rW^tX<tm"
    b"_>4NEjfE3hFqY(jhV_-go?~%E{StoV7sqB~4*Z^P?&3mSdo&xcqt1*|)0p3!(up>XdTdMI<L+yTPvDrRwX@1iqhnW_S7-He3HWc^"
    b"XS$SRcdgu8X+&;0F~G|87*TV=fVWx10eTj>paP}mw?7ODF-`~oGdcN9SHC{^b&|Jonq?J!omj=<uQCDhE+j0`F2di`eL!}BM?b@("
    b"pY!qliHR`_2OzZ1r$Hi6&_64asJPsPw@>g^yS~0;19q2#0Rc+_N%Yu5HZbZfM+xFo$C75{_wm?pN$|_)uSlTGJ>_zTxm@lj&wdB_"
    b"&ouK{S-|6UPr1Q4V<kW<%9ciqXP3>>TElK$H9j(#47)$wT8u(1dHd4EiUWe&aE!Cm{PFa`Wd~bi@o~6#Kxg;P2sG~dKNl_>ESTAP"
    b"H7Lx@Kq2gi%<e<QcE~`-%frTOdkN4$2NWv1Ucc{71YD%W$Kiq&KN%ohN@+#_If>XJh^eD#gtXcWk|t1sQ801|_8o?SZo#|HK%mgb"
    b"gb095?nwM{Xq`l{7NzXII|@bmo2&Zeb)$BPw|S?!1Q`myr=dCcG~9#J<w6?*Ga^+ELwiR8T=*RcP7}=41)sGM<<7kui2@NK-r~U{"
    b"mlj0U{b<^S{SG`7WWmLQoCZujY8QZEWQL$W&7Ju(9=gw%(<c5oX)0l=239y1czFbQWjQ)Ld>rDefH*Ua>AauOE3zsbZDWcyCuwc+"
    b"J;Z&HYJI~=+8w!!hqLf3H>FPj`k2&*LhF1cu~9T&E`f0=-0j%n$<`|;Y-4oe*Zaxdl!GpqYPMW1@}9v9qF;EClQu0H>nJE$b^9-~"
    b"b>QlB+8ABs=^;jf;qgyZPX#~VU;j(=XcHYI;z7GK-V9ej&_%lkEUeYM+{F~K!OTe(R!~fWp78ny4r7oE;5D|}lBj?Y^pFueIZn6R"
    b">-GC-t@=P#xhFGuD0JBs6n^?Pe+L+$p-ijaPsc0!DxweRsnuy{^r>CkMjE9s!j>q^Xy4rVH06`b$XhO3G2ljEBEXENHm7#oNP}Gh"
    b"yv$eBp2Zlg8mx(Bnz=qwDVf8c@<6hRjS>yVxS1)~XUcea*9t+5H$rw8mRraI!;jz4rj3U<3uhM-_t?xd3{NG~r4KZ|n4;$^1Can`"
    b"2&n`RJ*#KqGBMA_JfLMNdOq5YTFqR6j;*JB@<f)GRS1?9%E&-x{L9GH>Ep1J?vfdYKtRw)XB)!9%4rpJAaAy(G9z{Oa6QcVfzovI"
    b"Y^EvmEzx{SxwQ4L-Pb=zd0%Afm6M1o){CvOf5*?@Isx+D1PdfyRjO}fl^gVq>J(#8>Q+??Fd|?9YSRdGDGaZE_NlMH?J5K&w+u=U"
    b"ly_t?W&HhE!a?Jvu07=qWZ{@$?-c$rji;P(P<*MiPw<ai<|!X87IT;2T>y4?^$OU}@0t9oSBKf(0k?-n=AiiMm6d~sCV!|%wT<tn"
    b"4Rkb%*vQI<z5%@rYqRy@vSc^77l;d$k6GG|kGLIa{>kH_M`C3@8w!x+vMfm_+ec%_nKpXBj>TT=+AGuzxpc|O7a?op4e<B@r4#K-"
    b"pg1$}3hz|Z7+is3Dy<pgjxv%>f#keF5Bj;6TI0R;R7gj&sX#M!j3P03twOkHWAUL1ylw8^hxgu!*t;Jm4%Cd;xsc(k{C6}|z-sJP"
    b"6?FO2TKiUf?k=k)4Me4nzS4~E59ZS`ae1VUBxMN1%d$4;wfFF!<NEf(8+(&`g|K~9Yo6DdcBk2?H0;x6r;U@&mkLD4k(Z77RgK<S"
    b"2Zi`3X7Mmz&|ZlSm0H`rXn(w_+83YTDZVYnyA+T1ibv5d@4_zV_$F@|p~s_p99s)c@(HG*?Nj5NcJWO&l1onP6})Hy=1KK8Bibu4"
    b"&$2Ryo2<ZYN~B3u7sn49fWic#rCSaZ+EOlgqVPs(WM>5Lm71(fkkU;&<5%W!5k}*8W~-Wu3>!ekg8>(G27|O7YZQs(JPryl4bqNY"
    b"EB0NY`O$%BuB~Z~9*rQ1CQNckr-au9S<Ygbf7hF!7Kz*#1>m{!)ra>J;?tPBK<q!6nADWU#W1y*^M?p(O};@jWvPRXDPTtlPaL5L"
    b"18mItR$zD?%3>H!AqZO2CNuh*)&Ut3IVJ|W45y<$mX#)v5#(mfrVIkslquRw#Nyg>J|SjqI!%SppW>V;!*&gFA}WZo-xj+orcB(-"
    b"G{ilx&E)eS38Zq2rUP<}5PE`^)g+H<98dW2{~xLIz_P6X8tT)gMGAEZf5IUK_r_xG-QT<Olt7W+{xA|D4*VOuBa<5k_dwMnlH-xA"
    b"t;kalZ}4I1hc-o$LVuh<8_}u{-viNqJuGD&e@;}+VzPaVDi9Q_2~~=QfK@(v?$^i`2xwa(eR{#J5duTkznApkyeg*}z3>MlhqB5j"
    b"2OU$Pi>5c|$Bl5%l3i=Tqra5luXuBmEbQt<rDeC8m$$-5`g7?x{B@^v_m?uey(!7;sUj*$vf$p*Qwa@np%t-@oVs;>($)<X>}9k3"
    b"2*?~WUD~K!jhq=~0I+9^xa-H?v?kDwhn`wkeh_cd9B<-lQZKE=EQ7lrwCj%DXjV=&QP$9q#`!w*dPA~aP?GC8%P=r@X1M8K=@|2c"
    b"7ISLiKDoW+0!?6IEb^ld&!29YJc2MA*_bw6hI<V-zI#yE>mC$DqB8etz8E*m=UlGx_G!P@tADFs4sYH#SEp6yZRhgoq~G{dn)TZc"
    b"t?~WM!__ZmAKLFPD*nU!gUiEa;rzTl-Ff><p)&bc|5$C04$e=kllp1?v0ZIXYNwqK`G@=<fB5+EacA)9#_5;#tHna+?U(Af@@;20"
    b"9@aiihyBA!!~Zz6swb6Bu6Ldvo{U?|_viPGL9hC}_;T=6JohGx>ZA4Ud3ru8jh)Wo=&Z3k`tZg&_?WvHewn&ot#^a{vwo{lIeS~W"
    b">EB;{wZ{AJU4OYa%vtxj^Qn10Jvy6SoqV|}J{}EA(~HWrcXr+Qyc~SI*tz(+>^02!xKy}49bHV%FD?p?&Fbe57sDOz&G52hy=@*g"
    b"4)<GL;cMP|dsDo=Tu$6i{fC1?w|8?t?i7FV4x01oNx^x%nVe4EPtA9J{b6wV+5Bc+J)JkMCRYz%di$eKm&5*SdHQ7L^6k!b@1SA2"
    b"i^4C%r<?Z|`7b-)3f<Px+wQk<^YOZ99_HTPm&SRd%VFW_WPCZO?({AnJ`VDZce-diUw-&l*?)X{{mJYOk2-_=XR~O%&-?9ydGx0H"
    b"rP9B6YWAuZmmiDG^AC%TH>^E$tEP8RJ3A<S_I`1@MJxAQJ8d?r-a*}Y*Shd~hn3GeoyTF_`&v6YJsZq+ei`KN&DN*I+i(8PmyUVS"
    b"dN*o(SiGC$uFcNXtT)d0KlE?9U;6H7J{f#It<>Bvr)Td<Ur)?~PoIu1K7E{6`;~WnXa8ofoVgF@-%gk3v&XBq{epGb@9r-K`|bT+"
    b"yZ^S|?Kes%`Odph_bZ$}GLzbn{h_~CxhH3*P2LAEpRoC3-g0SQ4@S;CcNt@^oUTU?*%=6Db$Ix(i@!2c=PkwY6u(4_>02u=4&_sh"
    b"&NyxjG|ik<AnRvD&!{42;>9g^JyF3{IMbmuUEVbI+nr{srW>nxSvKH!EQK;2tv21%qZ;f2kKWF%o6F_UPI^e!OV_nly?NS5X-D=_"
    b"soh0NJG`zcP`h@g(&`w%!`)qfI9<e{7ur#C;!??y#_S>R*^!kwTw#P=+j*76I_PYstR{9@n?8Vy^U4TB3rAdlP+DuAJ9A&-XoBCI"
    b"9{NI#-2T0*8)@j2YZ*`zJhHsWa=L_u6K95iO-K1l1+Mdnr@iPJljuAkbXJ>J9c_nUH3ifM3P{nkaVJhFDG%KyvS$Jm@-rUc5XGi6"
    b"A9FoI%s4ry+7!}|#;_GaS)&=T*Z~f2fh`3pWVbo12O1QB2D-8f_^q#8f-4LJKVBV>0HjqrEq<ZaPw5!kZLnJj5G`P73wQLaRZiM9"
    b"K%>*|qm-fLo({U|F~a)~zLj_0w}O_8Z<Z4`A#sqicI<v6%y!2fT3I7j1TMgn`kn{<7s};~ju#~M%@r~1M(xyYH!AOdZQ@c=$T(O{"
    b"!OYTPn%6sZaYdt~5OK3(MrkB^k;5tz1+c_<8QKJ$#k2uBX3#}Wk_;po`MhxM?Imt^W}@1bd0V(FlCv*Td=BI`o}Ro9>F)W<@z|L^"
    b"XF#V6r?YsXL-E2(7=GkkMCYCM`n6^r(5*<qTpVev;FF9&{?e(OYd64Ew9W@26Bp~hXsr*r5eJY2J2d?c=2R|1(xZ4P!|kt(t$>ju"
    b"y)!IAqvaR{{N4j<B0Sbc0`r=(9{eMj#8+TP91aG^q*lQ!Y-}oTu%&hd){a645EWEaH)EmS8T{-kZ0~WWt8#=AeD5A~B+8<n6ng^c"
    b"DOfgE-I4tHMT5cY-m&M4k==Xlja=L5^_Iwn(noaq0Ky5n&$2sCBEqX?$4+rll5Y!w*=T1q8~9b{rp+$cW^<6ECK$`68!L!LBCX{F"
    b"qcN#e5lDZt(a0V+9;{-7m+%`97jydxH(`m%5vC<wyd~Ve$N@fdf2X*Ja2BB#{ANDzHxu`1Mqas$7hN|R#E%lh$!^vq)PKQpLjx}s"
    b"fI;qHILO=`lg5k?*<}!6S4ho{_V%XIsGrpVN5)DJ%Bca6Kl<)sIkUUV75wjI+R-SHF^iLljm^1prfcxu4BR$6diGewGWq$L;q70&"
    b"GPA#9wmn|l5QK0wt5y08h*>30%IGZFAYB7paNt;+&Ni4}w5*qEB1Ms~V8-Gck&$dYHG11+lOp3%%AEK&4@&WGTC2Z_Ymuegp?{b!"
    b"=0j(PAyAh;1R9PKN1Sj}be)M&0DP~<yfwn+5%8PYmyy2#U?oH8AN_s9Z#Nce9UGAMkx)baHfF+H43hcKoB6kT=c0`e)$jI%-&W$X"
    b"Oy$y2$l+PYq$Lg5w=?&(lbiNOi7D`rNf;vGhjL%I^L_fzK8|Tne~_3{(JG6~i-Q9*Zv(gPPv>^mnK0#B>9m=Of2x$=-W!bnQ5v-j"
    b"deHTptdX%0rTKX3&;;xYy%-_jfKl9~^i#A_VvNo1r_E=Od&&)BkK*LC$sh+w61OZhSq21D?;u)$eh?!v^?cW?bK89_x8?HI!z9*%"
    b"4r>`XYmR6+My*wA*E-tG)tjs4`>X8()#{T+Iv+K*W=t0Ru#0||Lez|0=J7`TX>U2^-A=WA>ZE!8l)3Q3gXM%`EX5eU6rZztgGoDa"
    b")*G9p1IzaMq_^~a+GWohZowqbog`fp*J8?1Q%aoml@7M~@YZ`MK0<s0ea8sjyYh^@bn?~66(g?L@x63iy+ky|wk{(l{!Z)9J=ArG"
    b"mS&W*LS(Fm2dC|8&7Tey<nJG_Y~4tq5BVH_oPqXXg$y5h_NQOdCF$=w(2J{2+}u;XpCrA*bqFXXIZM93zSAc3dbrJ3xBle6k(qVg"
    b"T_eJ=UYdtd;Yd*)XK)cdCK__>ABBfdUeI>P0eCkUg~f;SVT=u^N}@rm7vRr4o97U=QDU|Md{Kw66{LrQ;JsyrGP=gI)Fvcy)+)Ub"
    b"7m>{#+0@>*$Yi9ouj^P<h_XaZ2LrF?IU{_?$sk3<cbOp+oj$9lcC~F^X`|^^Lu<A1->}a!b;yz7i=?<!!=bE>{@QJA=-m$u99k3U"
    b"aic>9MyHqIpI(X$N}enX&9M=mVvpXRo?<mlAB%2ckk3RJ6eCYpF|B5FT5ptQFR5D5ZSGEvc0{Y!nhs{PLsOwwvkrpt$cQW)J-YEK"
    b"OXYH5<uVHb&sZur9UXs3U8v$)Jf5m^n9EzcBkzHd6p<HIwY?8m+9A4RenJc>i?37e6PLcPq|L{!?&O3|HXSuKR|TTi@)hmgoh;Ec"
    b"gE{6+XB7AVon2=vyr&n#`E+?d6r5xCwH6p;rJ?A8V*h<>pEMU}B-E6^>4Py1Ei;*F*UyXLbh7Jvea!aFqv5lA5e@(x*UQZN#@si&"
    b"@mO7UAd`Vt%mSC?4%2g=dqdCrfy;DcT>opvpZ5&B<2PXA0|QDMJHuYTeqCgyL;M7e4Bh$1aFCeuHShHIyqV?Sx5Dqscq!jvFlG+u"
    b"t$S$DVoi!U0<yb9fIgX88QFAB<1ro)U2E|)H+plXXW>a~l(OhIUMv|f3;gXUXP5`+dH3*Rtf9#oW=QMi&x-UcUIRdyJmv|wrAdQs"
    b"XTW5#1_IWC74+s=$?g0{oOA5?W7O&VMZd1UK=&AVDp}*_$e*&=1GAL{PQZzdiVNy!w!Fjzb)?EXo|t9fauwJ5<3m$?O(65%W&pt1"
    b"J7z*KqVJSFQ*8)Asq2-OH?7*a{k~Q2(1nfFBMVE!FJ9XHK5kyV*U6F#f1<PyZfStT8ZHyD>ayH3xD1{)%m(Sg4h)_fSayBcOs<kp"
    b"{fGfI%<X)u5Bp=!cE=cM9e?FbX3K?*#_#Zbd~j@L_4K=2o#r2n1@iH^P@Lr$-!OQd%;=S?N~3vhH(U1g#mD5C1>XSH&c5Ny0dp`u"
    b"!?%8?R5L<c_d#Ckx&AH6q<4Fmi~&fNOL~esBvnUC>d4V65k?hO%>t%;&6&G#X6_qgfi`ow7rOxhf>33&N3TJCH0c}O>X7!F8Sp&1"
    b"8)xE56|_}GAsktjw2c&*J9;cA<?ouX_mkHO-n9={G&##AEGHm=qnpA=`cs!dfyoDe`wivdwX#@3G$sM%LqtGy;q-9JnTTX%B;*wX"
    b"3#nz&?t~+G%_OXioN>4B9IK>n3!to{Y%_OzE~Ws)O~@nhl3U_Or&lhsb;>dqe7p4_5mpaGIdZkmhZd8%Q6O;#16Y!7tUy={tv=}E"
    b"bSrIpzAXr0TfYM<dAYI{xcNY}VZdb(jVnPL#&r7qJ)Aswhz5Kyc$J9tWMI6Rh)~k@Daood8wOS%_6Qu^Ae;=H3Hg(bT=Xhtpi}}W"
    b"=DE@L=DeaKv~eeZ!rsOP3)Qv2ci%T`Gnis;CGG&YiQZ7WqCm9OIG0Teh8_SZNIRw6K-<qDvTIVH5Q7t6a^LGMRG*ZLoNLz?VgrQv"
    b"%~rYUi;2aozQW<gUaLxhf$S<p3+KR7MDg{C$l;J%_{`-*Nxv}~pSv>`g$?d;HtUU<>@@!YGq0L7S;`Agw@@WJ4y_!*jEE}*c!A#k"
    b"W$8|O2~er;r~XvaafB(Y{F*|DVfi~~<Vf15sHHVn_C*En(HZcWx~lDK1M*5|79mtz1uPgoQ*jl;smS8SRde5_go?_8ApLY_TWR&l"
    b"w)MH2&%s{uJrHmg&csE}I;8Q|DQN2Y_M<sCn((}u1E@Uo%3^M6iqupqm!deMZzle7MoD`6G))dp{1-z8ndV7gW$0N6b~%K^^T}_I"
    b"U_Y7KxN&W^akuskWKMqF()PeRLg0m&#E@jg#8j*;LFY_nPb4_oG*<%y@hSfzhi@>Mo-@G_a34(P-1?|FjM3@F3INKsC-Nu4fKAL<"
    b"=hGbp`5;9@)xI|pJz);0qc+QYt)ls?xDUD_jn%DAk$GZ{s9>EmE3H%ey45_ZH)<@)xs(-EYIycuv{DR<LE-=;vKcV9^QtZea}guJ"
    b"Q*0{Dxh}>NI*^D(NwG-<G{rzdvEon#b#?_Y%p+;q%~+at(SmBN&fGa1vMi~rY!zU6!Eo{m)Yf3{A@KHttimj{H&%NkJ0Z@O1=0t}"
    b"s`x~WbkdOMXXrlJ1MdkdwnnlQy5s5mnMX2_fV{JY6oRg#K$LGowVo;oV1mdnNH1rgVTgSs3&&1W>%+tbW$LlNAFX!=Cq2Gn)5;VK"
    b"Z29_iiT?e&RV*60Y<7nYdrJcx)Bkr0celsK@p2tBQIYsrKh}5H=z9Q?Om-)uzsOln`iso2zZ_@St1Ny)_KBj>O&R^y3D4KS;^=nZ"
    b"!Eug5=Iji!0q#*2Z#Sb;MFWZT01x#BSe%T+IZ*(LBF)}6VUN@=Y9I2JZg5%;37wueU9YTrqgmc^Qxl=nj^^h_x%JL&RW9w5O1oxI"
    b"jz;?t_{nrmFYs2(epjn@nys|K=FZs0TJd6_cKuV$2;C0ZZY%5Uk5`?GTBn|#=e@i1M(hyr7C2bDdDE)a>}vD!vfeQk)9I);bi7IV"
    b"H=R=_AV}mC*Z)WxmDRQKsSas5Xs=y?kl{$_+*tYLv_TmC*er{48OVMJ`xRr>*b_mvNGE;oo^qTg+`h=WP2kpGJ){^uKpk#8h5_7{"
    b"AqeGNs2Zgl*|Cz99qFrYP{5H$$BW;=t$`oQL<UQ6Y2LqFW?zXVtae2BqPKVkikZt^llZgc`Le~ldV8}TsSLSXNlwJZtjwvI6PZn!"
    b"1ta1SDp^fK?k<m=a8734y@}ErN}ev7tzzsH_lb+vU`K1fay)0UFT^^6z6ctLlBvcvDBJI8M8g?6a@q&?ncdDJx4q2-honKAqYj)S"
    b"Yp|!lJm4vD4?XqLBBRUv0}BB|Z<%x8A%ITXxfMeQt`W4QQDhbX6XABtRa1#G8t7H~&}mhw=q!yxMz$`z&FMcM6tYs88oK6&^$2>y"
    b"620XBWM$RmcXSilDf<t9M59|6@Q#fYdB5o{!JjFB26UA&1>Qy8s6^lO`^vzyb+OtJa%>+;HT;{>-jI$9{*<cQ$QJT2CmzzZ_#XGf"
    b"@-=-2p(}$to8*IGvhsB9mj-yG`L07XUTDdn(auH~g4ETIa|PYNe~P+cX32{fGm#hW)D(vAcd)s9avRAp@f{l%e=XqHF_KZB2<KRa"
    b"|BjWs8D7Lth0u)nk_ZS3z_Pj(%P|(10B!@kqt-k#FjuuV!oMiRA>F}aRzkji$uO9Ndc3s7XRoIc3YiduIkZezeg}&Vf^dEg6mnT>"
    b"{hHIs>$I!at_#(gS!56L@PH3R50a3_OVBQLtG3O96^(iZ$$fh$?IO_hT=K`nOuKp((D>`qV4(lZ;}(_73CDB|5v<Q{V;%l?9v<99"
    b"D6!ntf2mhtdONH|K`jxNqLjIC?hR3-fb#Sb1doZ-%8C9LFaY+Di*aOkL<x)tovJ&R3`;4BB&T|z8;IrJyk{QJzRCWB1=YwgTOO+W"
    b"yf6lxICR3r_h>muGa(GHLsTfCXn$y(iF);OW<(t@jZ+kV@n%dcVcIz<cbw?tnjP#oj<i7vODKQD7vwIeF4@ebK)*XqeX}FKq2uii"
    b"zCwShrz;g1f!Ty5MnXA@4r`KODaUV5c|W>VEQ?ngStXVLO>3RTJ1ik#XdH<93{V=^99f{+6U>HTNApJrQ6q&sVgv*f#w(#Pc|nn|"
    b"EhNOQZd&<5@!+s@qzi&X3GFC%;Kn8m6W%os_Uk8?yY16PRhuolBhSawn#36cu}L+D*c4eI43~NLB&a)95F|q9*_T8-DAU~iLvj>Q"
    b"ozV&UXMBWq0UD_|KaZQ<!xalY67ucfX07{7B@0-gn8cD|%k5&s95V+DP?Vi-wV`9jEtU2#_|Xa6k)N`rb*JDtz@bb-s{FIVpjSG+"
    b"`;G%Ngd>(LLI@=w24A1_99A^}FRMY)4sYJ3RMY1hKo99Z^c+`$C<el>^XcTC-LT`Orp-;F^WFxal!S@!q!h=dW#IuB9fE^d3DGzg"
    b"r*<JL--;fIR1970`ekSsP5{=M;7uby7W2GNz?^`ehP6>yIv4^<NRp{Ai@~<PoB@Bq!g-6)<5r~U%`xLLS|@-lk(gkId+gRM9Gj&("
    b"LmzpI#mJR_Je&Guv$PX-SAicI-H}w0Gf@VhhwyC2I==fZC<m)V5g`HJ@a@=LI6PamOrQ}UMQ+Ba+6&X>1<yl8#E&{5VhTiG%V`;O"
    b"b;LLfKWk{_KETGEJ0q<K!ci_)glDDTnWJSKl%!;jLCNO8KglOB@wz}7b`N%thed!gG11M;m5KugM7?CZS73=yNqa^7pMx?YZ^o>3"
    b">hsp`O=s-nzxa6F>|E5^^|p=9LDeP(*>-An>*P%KylK<qH8y!Z5zwe9#v}j(unr1b={Y`HS<@k&ik6WF8n28G72#|GPfCzx<Un<J"
    b"vZu?%Y`G|-TcOT=*XTP@B|`KM7RN74(aa1i&!yy7&^Nv=8Y)s80;{>u!FoTPve1a}a*;>}`8Vy%dvY<w_W+I~P~7>s%t{8K<rU<Y"
    b"(KEWlQr-qQ%DlyH_jwoo2?>o7e{riXGay^VJV?fIqRJOdU6z0Eu}ma&{@F^1kT`cyg@`YQ^~kV)0Iq0JwsP5WnLP<_r<}ed7O<Du"
    b"m+<r!dhD1R2m|RKXRD+$Etr5ob<vc9L6z4<XCYCvRw@TZ*94&Mja&q!CU67V-wMpB5sbH0n3u<g_4Xpt|M%e~ESNY0vhbe%qVEVC"
    b"0f$|H{;J1th!*DQpgiy<0kmjh%Ro&cNSVo`EYuMd1!5L~=w2=#@_cyonkAMaFDFV;n4lF-N=aH$;Z`-xV7uam<#RRktEuKM>8hOV"
    b"f)SjM(Q;G_^c))k%ZOiw42=lF^|{xC#&v*s1kF+W$=-jn-WQf>8JI$J*S0WeH}g<sj`7iQ#;9C4+HmSGc7c7|(*_r527Sz^fMI*#"
    b"{{3@3l7m`9IV*RVKQt)VyL4zBmXZZ_0!QTZN<*neVoRzuWEPp@a3bgP>ik;CJP|AJ{v>!e-t%nPfh)x$7DWRUt@_r|TBr3>-H6~X"
    b"j#qqUkDLkf)%cz~AvqJXC}q{_jx{qkX?Db#t!(2Mmb#6Uw*l9OuDc@dLrlkitI+WixgW$Bv*EK3g4BqQ5x?BvZY|zq0yG}NJ~XT$"
    b"g#Ey?QH;j#Zx_#)uF)HFR7Ft|N0=mU2i|%cd1|9dhW0(u$ru!K2K%?b|Lw7VP5#{MZJ=-AkY)VeF-H*o4)kE?YF|gSO9n@6DaX@?"
    b"iQY>oST4PHnB0eG5pN%K9FeNHY}{LXJhl5eA`#P-X#$BM2tcm3TcI8HL;czy0^zYd&gd(qV#dHdjRo#;dQf9LP8TTdlS}M|`F_@^"
    b"Ny0Ot+}*?R_h@ke-KSgTL_ZZ1!`lN&<FTSsyyk6cpCr*BZxKd=)YeD%wwKm=HHC=2sT9I(E|Sz2g%N+xEJ4v4u~T%<RijEZDQcdI"
    b"874>YudOm0#mHJ3weR}9xz}}(z*U6J^m}gB+Z9fjK-5|Q7<Mp*W+<t+YLa9*J#%X`n=daGj`?*2MYH0eT3K`E_w@T-WqwcL|JSS@"
    b"E1Nfcuw1#mw%^rS?RxVnEA`$37G*oUTSnjAMGt^oav3mqb<DDkb=5&_o-eU3;Lsh-$~p)L<dCq~#f-MBf;pe5zH)pr<vj0>j~-Tk"
    b"fN=PXxng<`8lB@-L3`t!;J6Ds+}WW|pCp&z;6ypUsjr^Gc>d_-t=--nEezOy^-QQ8!z!Q7<<XniG?v81rUYtu$iASpFzc^7xd+&+"
    b"o)M*f<1j(<#iKJX>*&H2OoG*?7vAcw00#RylgE&(XdvyEcJoTh^yV%(JWbrMWa`YWo&(i=+`V6VtD)f!aULHY2VDd-ZGbfhUru%r"
    b"(57X<AdBajTfTM{LusKW^(%}z`elXhixz-^Bu~nlJYyn8AnloZ7FEFIKw-)X5{AQNNj^`&5>{m7(`7n4OjvLkZ$K?j1h)CSS48))"
    b"a+f53^TsG%X5u3lJV7TFYbu|;$94cdn-WUe?P{e_i(WJ{2MM{@r44)%|4RfDWtwe@@-d=Sehn$gD60%JBIqzT3!G1_)oQkmb+Y@$"
    b"CPOhr?Pt(d#<eGJA*%*#kk9^fve#dZXQ0*6%$c=fvM9sST{yIXjL46Rr>>Hej`-M=mP+A9Vy$o^iRa>F*`=%~LTPW<u*u@ZN(p=L"
    b"+<r8VY`(8ENTV5>U0>N~f%d1PN3=yl1Ju;mKT$P|C*YTHgrT>@8_OEweBwh}e}G%47)1=0Bb2|pOEiKYZD-;QZ}pHh+U%IS!&>cp"
    b"KC0J=5tvt4;D$g0khe52K>Hm4t5v&hR6g2NVYQu2-z9(3YEQipFv&+aB#12?^DK&ZrNE*X9AKjGpzk^N6VQ^q-d<z~vX5hp=1dfs"
    b"hNeFu%}$s*P+4Ct2D>GlC?3{voM0#csb<(R4Q#fCToZ#p7cL3uzbeXY^BuWr*P#zi&8~g8Znipn>uI{S6NLC}y94=vh#59$?etiC"
    b";lD&F0?V9~U-VyUah#W5_`3E&%f!|fhcHqcd9fHP>1XY(Ue#H-W!X7uhbQ$4PRt$L?1?+2n*-4oZ(Tr|-*&qR=33>qHXg>za>m+T"
    b"OlKz)6>!6}8AD)vC8ND;y{o~D(479R(x{(S5J$SPDa!NfnQlPDKfrQ*GVBHTVca(LSPr^zG9y>Pqhe{ZPO~1*&yId5g`<N5T}cKZ"
    b"=afBb_yPHYY<2DVwK3o}q-hkeZ4{g0YeAueOVYOR!;RT2Fap}3#K|u6jiG)jVxu;!@O^?)v}=tsbVah6KLt$88I3Yew`S;LfggL4"
    b"K9OZh3A>(E>J5DzWHud^L&%w73HlRY<-?nLOd2EU)CTD^>X=B6GcnT)SK?r}Jr-m_=4G5rbcg*7CM?pzE@ybhGiPxDffqCnH|gT("
    b"B$P^SRTPrR%h-@KBd!Ti0cs7T<Pn^oEXW{wsNocYFom-An@$((Ai*5#_!0e&)YkR`tO>g4U2mc%TCu7&_H6nUT@}(^hZSw&Z9)K&"
    b"*DD3~kkFNw0-zQLNKPS;hax2wlB2Jz7$*<5wqRNO%Z1|l53j4`CB{V44MrN+m}*J|QY;|0HwI}&_N@+jGwQOjk)p57%2cz6D8+kc"
    b"fZsF^a|ZnhTK!@^eU^+CK^tsB1Q>mZMuX9GI?E(j0qP*_%jTOJ;{|a~xStdw{PYv-N!v!wV%t<E-nQ|zZR>0sG84s5{})h80|XQR"
    b"000O8001EXIWX!7`2_#~^bi059smFUc42I3WMOn^Z*DJkF)}hQV{db5ZC_z_F)nIzZ*J{Z+ioL85PjdT82NeE>idNUBv=GUz%C*Z"
    b"5<+NHeM?4+J!WQ{Xn}p@2lxuUgFoR*I2|XplNgefcmN5@9(lS?S65Y6ovQxnS<@^^H?FQ|%!~J$#p|=Pm(9zbrm2e!UkdSpwrTOa"
    b"!nT`f9y6^fEIY;u^E%~hyjCP#F<Jx`5_1^gI#b|`(Qf5B55qLYc0+T#Xah~xTP3YD740MAGOCnq<RWICTrQGi$|eve$K_7OWgfep"
    b"=3%T$^^!@k8^542Rpr|_tTr@u)365OCrn{-nrYrnb;TyHQ@1|9UV{nPu>&q%4bA4_4XmZUxi+3JT|@DQZ8vpuH>?}FBy1e|yui}8"
    b"*LzOgY71Su<E=IqFpKTqG1A9`*KcoLG4R3Hy#4Bv56>E5<ckdko*(A8UK;!Tr$08@FSY;l$HmRmcej{D+-%$UCic17BiZh=pS>Ep"
    b"IZy2rX&r|(oHgg_DPi}BzFX%uY)i>wyF+81Tg9Xnd(gZ}Q+qXxcy55}X<d)Xio-_r97>l{o4fOi8D8&)5l1>!Y4f<vdtmC$yP5iS"
    b"?pD?D2glTHE;sE(-Ju&&yQxc!)LJVqo<9I>`zh}*%G8fovU{M*JCeAu)*0oUa}RL`VVXImq?hJ_xaz2#`DLV4wO<%@UlaiKzyTRn"
    b"?Zvc{$?nJ+w)18?-?LM4=b@fCi92W~Bvan1Q}Rw&E3DQ0gvdJvbI+x-+?!KEAKI+N34tl!QPNmrm4ekbz_<IupN8!ibGz!0n9~Ib"
    b"ZECKu>_`@tj4uK|P9a!|!FyjY=5#PTCznJv$!1NAdretuDVQ-ThOkeVMY)15bB;3t@p2vzXV?13Lm=aj63rC*@9+BGGI_{}^?=x{"
    b"F<Qeu_Cvf6=Jo)dM~X+*9EEdE=XqMj>9QKBq_BmgcfqTuP4RHKrr?|`9_9w{B*;y8m5s8Bye*mgNL(f|PA7KE3YT5VLkkA#hxM)e"
    b"prlL2dPYKsn7oNLTIEU>#F?_hA}4Kx4@yB(TU=5xmE>eBQb$LNd!amLFhX9#v>F7ryD$s><~SFQMaDumEy)+F9WPm#VmbZ@FN7-6"
    b"793khz8J2GDNHF7@9a{&dwQEJ70)_UrK4h5r{omeU|b52N@SA_mXnn_GaYq=SB26s%R(Rv=Wc28?X#o!+i@{}Di^C0Tx{k4T>RhW"
    b"V(v7)Pa$M$4fOj9<PqBmZ-f+2B4nhzyQAl6LI$mIDNb&EijdvoglvrV;^~A8=8;Ld5F`bi(1=0t6nv5yB}zJtG}oMDbRJabqabgT"
    b"Lt@HMoFtJSC1mwa6Ec(LT?sj$?oo-%TV|BtV3|<RJ`z%vyc8Y}6AKxhtcctdZpamFg2y6-=Jqi{&YFQ9De+9vm~4YUB1aG~SRP$5"
    b"{%aeRbuQOxW+*3KN)af5R>m09zlxBP5m9<{-kAjViJK@5D}{pR;A$3`1XUXcKSc%o9XDJ^u4HgpGDQAqLS7FqrZ?;OG)BH1I8wMi"
    b"UcGM4zIpX>H}KCeGS`34$m|g=ei{=OLV~_)(4w&W5Jf_N1kzC~h!k)!aym+BwP8Xhf$*udlUtK8BTzf62&j)t<?vY0DsGu2B1SmL"
    b"6nzdRCPFr(R7hC#XsV{Ukp^8^VIhYYiU^1}5DYGTPYYU4XlR%<q!L;b6m03Fz)yw{VnXDQwB!?I=gE3yQj&s)fUbo!nnnJ^phbgN"
    b"Sp=O_j94Wj$*g!PpzPoZqv$Ot&A@YsBf6QvzQq$|WwS!ZaW821_q@Kl1ZC#+_HfNZU{s2$7t8Aqxeegm#kpK9uP@Eb&$vr|)F9UC"
    b"-TL?6@Q(04u;sn(<01Nsy6GPNbv?kQTQ|dIUN+79Cl>ti%dZFg8FK9gTR*4puRlA|28=tLH#I|>&%gZm1p2Eyqkg>82FNf_`R~8&"
    b"e0!6qi!18;cFF*zUEyD%1`2gk*={e^)xmoVUuvnmcgpC$LS5(Nk?7r3OfnQhsf_dJtUywxp6j!>&;A5ZO9KQH000080CakGUEhzs"
    b"Os)_B09G;p0384T0CZ(@baO9nb8}-cGBPh_VRLj}b7gaLX>V>WaCyBNYjfMU@w<Knj-7VMSXM+@e#8^q)ThX?=j_;H`_lFt4~C*3"
    b"i5I?xq-?2a{(E=vAOVs}?xxez<RJmOi^aaNfMr>iNy&0QD8pw)Ztm|VWD(}^i=Q*{5|%6Clf^oL*);JZ5~p((k#s@I6(bqT!)yh("
    b"Q8BPAtJe$TEX_+2l-rCIy+xkJ0yj;gg2>4zU(>)3R!l+vR-}o5&HQo|g);?t3qKW5zD}~OfGWe7DG=abL4$OSJLr=lVl3+ks0emL"
    b"W0tHH=)39l4ZS^kc$nUO=#wj$o}@{c182S7<mzVfGrjngjEQ$lhr=QM?VaD=!@$w7H@W?V-d|l#rts5+iJzzcq8B$;@96p6+4YnI"
    b"^*H&<4-a=Y^{7W)5g;PwZZFR6#pp;3Tujg2P48e}X5AirN)Egs@x0Ne#5+9vlz=dMf3HMk$Nr`W|INm()0?wJr69`HVLPWi0-qU6"
    b"f)&t1x!II1!iZ7o402Ya(KEB1K?W#ESv-1A<TbIlR$eD8O^YI+c~}I`l#>`_+ZT&d%vrh46CwNo{7X?oc2VXw2Xq|Z68Q-WT7>aB"
    b"^3h7D;?72B$y@9%!vJ_|a{g$Y|HJh>dVhIMug~6JPOK*m&n*w}2WiF<+sbE_L;Rw`7gRMK)dXzUpW6}O@Fg9GjK^Yi;5CT+q9ErI"
    b"^cqAPCXy6xgVHbwOG@p6MT>q#vQJ+1Nsz5+2z1!^Lz*zBUY}drIthamxRAE?%Y>fYO)lu&<^AMiAAerl-26-@H}9tW*EM_*lLsCj"
    b"xV^i1pl4TC^^fU4r<3~E9oP!|3h?hV&(pkf`GHVkkS0Z`vBDPu67T8lq*o#09tXmm+iEeP(BpDi1b)N-wnkLSd;iNNeYm`y-qHKX"
    b"+0|645I^Cf793a!LD|)!!%sbJQjSu8PSG-P0RXa|>{=fhL*pig4c=$#0w`Cj;BONk1KVdyfN4s~fC2&t64-6k>dI^^z78luZE;jn"
    b"Z+w2?ucHzsQ7q<62rA6iJnAC<LvuD~aauB3_;D7oIn19!2xgryIg6NIaG-~L-GGVXFs0yM^DtRfRBF=#Z&}e9V0UW${Oaufg8l?i"
    b"O;dR8$6XkAAl0+$E?^96o#YYz{_<BHUhK<{0p1olW)RTzY+Eu2w2GKBK$oDi^<u$tTiF1jIW3hAViwcb&u9iAO|jmuNHttjF6qzb"
    b"5K@bDVJm)|-IVQGh<$=lsbYvv?81D>!;%@e4ZLo&EC-bb<@Xjf;|lqY5p=ppqnY4lh8qtO<FHSLn>YM_4ni^H_PG(O5zfCDa%zM6"
    b"3%M`T;4=yGa!6R>&mvavLgI49HbgUd!m}QE4t=OTp20rBg(mlR1C7!H%$K>J6p(blx*_~AvVsJWq@qTFF-}!bDpR>$O`<6MyzI2R"
    b"v)fyGbAEn5eb8(Vm_T5Tv{!4x&oT-UUP7f(xeYLzE*1rY7!0}7PnOK)czq<&C!S+QK!}m1ejWw(sU)&TMo*Z;X4a?8@xiCfeE4ZI"
    b"gulmuWfH=VG)@fZwfF8xep=9#hF59&nF6kDrYfP#kjt<S^~Eww#&QL|8TF&XW+0|YE7qcHzst|3AZYq=I(fLcv!0w@D||yN{0)qn"
    b"7TW}Dr3?e=vqDQz<#VRgh|rMJv*OWu_;`Cf9D3FhauOC$9~L^sBR66fB@6!#Jv6D?v?%w_-c88;&3g}3T|(|aZK8>ueRN610V&dT"
    b"9%#l?Q9M|1ioLp~5Ym$+1z1XmUQ!8Bgc+)tgaFwkKc(M2j_GLY@VdubMQELe05DK<nXdS6B#1KKw(JxnHk=R1+p#k6w_<42HbmX3"
    b"Whx3l?ZgK^O470`kF|+ZjJ6V<!Rjt>E%%uTvW1{=3F`ff{?jP(TevKOEmk{eZ1ekD*_D^^BTHJ1FsN3>-pZMkT5CsOn}B7dnRl@u"
    b"JjW`-dcyJ<Kup$*G6ZIgNok5KUelsXGtK8TE_GY44R*H?KKs#{{jauIiAJorOEz+~KUGAPH2nFqp9G99ph8eW;or5L&(`xLL%Mtd"
    b"s+j5|`ua7o@c{a&Rf5;Md0D{`ucKakE9o{WZ9FE!QgN8r)rq#RSlDmVG1cADK_wdu_d)=W<ZL4YR6$7wFep7BOma@f{9khoT|HIp"
    b"+@%xzWPu9%J6CJr<bGJNo$9w276=AH+LtUi9iD8yl2h^p*8U1-Pkzp7YF`C8VI5(?<3an3^Cxm!vr{o$54FwOFq^%x&`h_d1rd~P"
    b"bh&0lX-n0q1NFyn&eGeQJ%{XN=V>|?r|p*8i(#}&@vTuxq{$*&($8$G#FrLx`Llg$%KQ=%ee$h2s_MSxk;>;a0!)1Q+Bk~gxlvA3"
    b"o68|k$>W9e>OPSxjKRX85Dy?tv-ud~n6_uGM|8TPDm}%v2Xe+3(+{gc5)e31RKgm#GU#(yto?{W*efA)7GM}(EXj&>s+ju9*Q`xU"
    b"=B|p*W~jim9<3tc4FT)PkQd-8LH{r|gxe7~Yn8}vJ3%VVaB+6621T&m#WPo9k)MftDq`t=7x8`4>eCrSvXwZy?z_0IA_-Lve1{1&"
    b"0Ks`g{z|mIUY%h8?zEGpE%*Xl_rw8guc2CL)wblgFNX&Zo$X2!PHPw(*m4ZTYUGrD>Y)x5Nz(@pXMWyD@|p+io;Ucfe;6v{LO_!X"
    b"6Jym@jrqHj-Q@j|(?>I%LwO}rE+6Yxjw780JKS_~adt=VZm#jbVH#0Wd%IVX^!Qpd%VKamvCCJW;Cfje04kEQ%|1qN900Tks1$;l"
    b"CfGW}*$9R|6*cuciv8kq{WCXz25FS$aJs<ONKw;R`FY_uC}hb7H)`839<}xlX1MJzo9|ggy$kv6+x8&H?OdlN_aKe4w1Dcb79nV$"
    b"LsgB)rx(`->AsYT>}l^dq(utJPcUj()=eHl3Ft>~vH^0~i@1CL(>(#fmn87>xw=FtR@jaW@ydZ;mLU2|IL9J&#lqzZBj14sxx@2D"
    b"d=eZR@+ypSD6pynKAeRcP#anhDA&((e`{lBz;)s8$*0YMYXPXOa0F?`(KA<2`pGh4_NGs^eewe9<KDnxv^<rkFLH^(7IQ%C#prQt"
    b"DagNWaR8|;6yU2ycS8kr0sTttYL9HH9jTAl*(1j|Rh<@WUjZ`?Y99Wt_ffJ<DYp>$GoCuJI&N<Tc@1$GmIZEEvW8L`6lHU?0ZVYk"
    b"w)`RpLx`j%`<o%Gy8%8zVD|+1$3+Yfq>tjNByr-jL&z*Fc~b^V=aF-Q)b_|RWF)|SYQZB>*vPku;s<<*)BYQ=UGIea_#>k2faQv<"
    b")sN>TT;r9J9O@5uQVp2@3Bd{t1X~|6)H03cQ0%PpjNc5{Z(K0n1N_HxAye7j;URn<9`%Xq9^rs{G=lG=V;CJB37^b>Hbi_xw_y;b"
    b"hk)dIBS+D<-9vPXg999XgBg%7Zo4iFyN3{KVI4>DA*j~d1d8zIV2EG>wFAO)J7KCo1r<OoQf_(2fPmYzK1^>grC5M37<NoR&<b#Q"
    b"0IXV=&&cHN0bpHy8N*5={Gyww6i`E_8v7$q+X3D+0=|1R#Eqb&Dup4qnb-tlu7FZIAg{^)he2;B{Rj2_2Ba}UBRDbmQ=cWoGYo`B"
    b"66N5{?;+}9+~ib&Z5wIyN&T;*2mcx$wSo#ie$yvtVD^C|a(v{N+uqi0=#CKY1n`;;iGZ6Lkn?BTTX1l|aj@(=!J-f2D6aa(LuGY1"
    b"YBN5c@IUqltm_CpVCd<W1|`Ghr!dmmTE}{6ic5PU)$61C0=Ocz!K-N$JEsXX%$p9WZP0r`UI*wiC#K6aAb}EY@enkEmz>@R;{k>S"
    b"KtCFG>I896n}<jpkw;xd7~yeIlk-r9m}Xzy)OEz0QC!)s@>AvGorSh`W`m=1m_;GOdprm=AUgX9)r*}J_pq}f?-SS}O3~HA0bW2<"
    b"S(SID079dViURVuNikdR@~~->B0p*u4478MZI8&K5D>j8-!??kxXj=nyHhbhWA<&04XXPWn{Q3URbF4|PaO6nuB@!^A;AJlH0?q+"
    b"kWVrCWFDg4(tOKr-Ff|0jK$Sb=M{Y2KWJR*>(nd6>YLzI9K)NZ?M!qsU`B6j*s6iSVZ>Q(OmO$2O02JGV}C;<ADfuNffz|3-cr%{"
    b"t)QY{PWe+7tyvL)RI1zXYLpj{b|n~myHUWQJxr59lrAktK9P8_u;~iLMVKtd*1BBmpNKaT0HiftP<{NEtiPSn>UX7zL6$}lo*j70"
    b"j`z>|NUGU>#2UWB!5-)UUxR=vIK0<yOX0}Ne*&f}WcOAow;4wH<ldOL#_$UqmFlxonsUzcj=Pyga1tB&jdKYWOFQl(>IK>%SsBQ8"
    b"uHE&;8<z?A3dnFkygbnMq`3I*HG*kLQdo^TTCr<3phfGsDUPc9q;=oht5*7D8#qK_ylFQpyC`*vh}(C+J_$>A8_1TLY^K#_D5k02"
    b"7HQ0=CRX!)BKE^XaG|VzPm1g{Y6MeYw-4Y)_iQl7n%Y~f6(%;W+#SBz@>ieiR~Rj!*E{e7q5GQpk9wu4KKx;u{W}O6{@11>J7Z1f"
    b"!p|&c{^us$Dn=>qMPAWH!2?TL1UX{~ti_V{Qd)R3g^Z0kp^b*N{CU;!Xp-maHoUO9K*Kq)u^-2}e{>&#l&3Z02L>i>Xz6E-5oywn"
    b"Df}RfW1nZ!j<}h_p67P^Y6p!E(lg(3Bc@gg6=XZDq0JONLx69#L~D_&-e2L)>m>6HM;9?ex~ghRD5q^Zzmd53|2=u^P)*ry8bQwZ"
    b"TeUIyV)5eZlvwqfQ}HwrlAEP6I?Pwk{SqE6EFcEu7hPlpOoDj(4HiY44ku-NvDVofyERls5u7r24+?}l3uAMflRMc#7Zj0G0j!n)"
    b"H7gvTlQCE-$M=!iJjS5cJ1NH@#xyzyE5YIwnb2cWD~|9ApI1sPN+KrF7-^_*^$MS|4*v)l;gyv{l!wFi;42KEUBb5k=hg-TxA6Tf"
    b"-cN*39ZG;k&$G=dcK4{b?&R5%i&nd*;#&}rK)VzbcQ$5`geI5fG3LMlJ~D<%iC-5}e*DFe!F(NOg)Pjl57qRXCFK~-XnVx^lyuco"
    b"dWkF0>Sv|k1J|(O$%;YYp+7K|kr)qF1@CiM;+gf!fVczCv-rai##<Y<b@tJvyo2Z+jrKD+H=6S~UXNnYpJwGiP6hL(5N+#zn*=(H"
    b"E6~rto6;pdV+qLB?YW#}Vp7N9^|k)EM8C?@Z}8R`dh@`TAEdK_<<HHBm}mx~@O*r#DN9&+ktUp3+}YQw;9V6u%nxH?&BG##{H=w-"
    b"xq8_qNjsPTszEO8){zhuS0Bj268l=(<swIVY!R;eb70>X*I!VNoKKxgn0y>Q4e&gbfmC>eE3kUE`AV`N#^tnXm`~wtM^p1S=_gx("
    b"%TIdgi_vTZE}HF1ookg8#M;f2Ai3CmVXZw@8D#4c*>+k_sDFZxu+!fEkmW>vJe&LE6+M*?2{9OrdG*+Q(TiaSMBRDI%Oj39Suw)1"
    b"vam9qn}cnDy040fDis@cXD;~1s-Pybjquop)r1XxIUT)oTC7ytYqC<`5s|-<Q8nC%wjB&=0^7x)x-pR|tLvMcGVJ{qP)h*<6ay3h"
    b"000O8001EXv7?wh(f|Me9033T6951J0000000000fB^si003-hV`Xl0Wpgi1PgF@mMJ{xBbWlqH0u%!j000080000X0DSd#W>+r&"
    b"085Dg02crN00000000000Du7l0RRAOX=7z>b7gZcPg7GvEk{sHEi*23cyv%p0Rj{Q6aWAK2mk;8Apirb5#?+V003<|0015U00000"
    b"00000004jik1zlLbY*jNb1!dmb7L_wGB0CqZE#_7WnW@%VRB?HaCuNm0Rj{Q6aWAK2mk;8Apopew6Jsn001lm001Wd0000000000"
    b"004jiH$ngabY*jNb1!dmb7L_wGB0RkY+rSBX>4C;WNm3LOi4pUPE$oKO-WQxO928D0~7!N00;m803iU-0yI-41pojn6951!00000"
    b"000000001h0q{fs0CZ(@baO9nb8}-cGBPh{WNcq`bZKl~Xk=|^FLZ5Wb6;a<VQy|^Y%X(lP)h*<6ay3h000O8001EXJZ}B{xC8(I"
    b"b`AglApigX0000000000fB{}g004Alb98erZ*y~FF)}hQX<}t~Ut(`>bYF0CZ(?OGV{mX#O928D0~7!N00;m803iUaFxroG0RRBx"
    b"0ssIY00000000000001h0aZ@`0CZ(@baO9nb8}-cGBPh|WNc+$WMyJ?XJ2M%W^XQYc2G+J0u%!j000080000X08rLzORN_F08dZ="
    b"02%-Q00000000000Du7qQ2+pRWpi|MFK=^mV=*!^FKlUcWnXP&Zgnnjc~DCM0u%!j000080000X0IFrt!tenA0AU0G02=@R00000"
    b"000000DuAPXaE3oWpi|MFK=^mV=*!^FK=^XUu|V=Z*qAqb9PWm0Rj{Q6aWAK2mk;8ApmO_W#eBI001gX0018V0000000000004ji"
    b"6>9(hbY*jNb1!dmb7L_wGB0m)b7L_wGGAkFb7^fZV{mX#O928D0~7!N00;m803iSjWNE)43jhG*Bme*&00000000000001h0kMAo"
    b"0CZ(@baO9nb8}-cGBPi3b8}-cGBRIdZ*ysFE^~HJO928D0~7!N00;m803iT6Htnr@0ssJ)2LJ#b00000000000001h0S=1*0CZ(@"
    b"baO9nb8}-cGBPi3b8}-cGBRInWo>VAc`j&BO928D0~7!N00;m803iUGBJCg43jhGk9{>Oz00000000000001h0mY2~0CZ(@baO9n"
    b"b8}-cGBPi5bzy92W_e#@Z*ysFE^v8JO928D0~7!N00;m803iVH&blGz8UO%%O#lEI00000000000001h0o9oR0CZ(@baO9nb8}-c"
    b"GBPi6b#7l{Z*ysFE^v8JO928D0~7!N00;m803iS}1*a(Z2LJ$N5dZ)r00000000000001h0ra#00CZ(@baO9nb8}-cGBPi6b#7m2"
    b"Vr6(=VsCGBUvP47Vr4FHc~DCM0u%!j000080000X0HjF<RaON60B#Ea02=@R00000000000Du85y#N4oWpi|MFK=^mV=*!^FLPsI"
    b"a&%v9X>w&QaCuNm0Rj{Q6aWAK2mk;8ApqvPjVEsg005K~001KZ0000000000004jiy}|$hbY*jNb1!dmb7L_wGB0#xb97&0Z*6d4"
    b"a%Ep)Z((v|E^v8JO928D0~7!N00;m803iV6Kze;h2LJ$P761Sw00000000000001h0d2_u0CZ(@baO9nb8}-cGBPi8Wpi|2b98TG"
    b"YhPw*a&32Ea%C=Xc~DCM0u%!j000080000X0A&VbH_8M6074D`0672v00000000000DuAa&;S5*Wpi|MFLr5UWp7_;Zggd5a$$63"
    b"WM6W0Y%gJKbaQ!bV{&0_Uu<b^Wny(^Ut(owVRmV6axQarP)h*<6ay3h000O8001EXDf5{8KMDW<q!$1HDgXcg0000000000fB_iR"
    b"004Alb98erc4=f~Z(nI{bY*99VRU6=UvhM8FLHHmUvqSCV{0)oGA?j=P)h*<6ay3h000O8001EXXI%V<*Z}|lhywrsApigX00000"
    b"00000fB~Q2004Alb98erc4=f~Z(nkBY%gqZZC`D5Y;<33Z)9a`E^~HJO928D0~7!N00;m803iS@DS_d+M*#rp0R#XY0000000000"
    b"0001h0k+}*0CaC}Y;!MeWp8hDb7Nm}X>((CUt(o$V`wgLd3R7t0Rj{Q6aWAK2mk;8Apkir>InG-008t50015U0000000000004ji"
    b"swx5ic42I3WMOn^Z*DJkF)}hQV{db5ZC_z_F)nIzZ*EXa0Rj{Q6aWAK2mo|?c3t0(zD%wV0034p0012T0000000000004ji-!K9I"
    b"bY*jNb1!dmb7L_wGB0Lfb97&GWpi_BZ*DGdc~DCQ1^@s602lxm096M70LVcC0000"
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


def verify_firmware(args, firmware, notify, *, components=None):
    from fast_session import FPS, FirmwareBootCheck, firmware_model, run_fast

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
        cpu = model["load_ossc122_cpu"](firmware, timer_scale=model["FW122_GUI_TIMER_SCALE"])
        result["image"] = cpu.image_info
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
    window.title("NeoOSSC · OSSC Classic")
    width = min(1120, window.winfo_screenwidth() - 48)
    height = min(720, window.winfo_screenheight() - 96)
    window.geometry(f"{width}x{height}")
    bar = ttk.Frame(window, padding=(12, 12, 12, 3))
    bar.pack(fill="x")
    selected = tk.StringVar(value="Firmware officiel 1.22-aud · téléchargement à la demande")
    ttk.Label(bar, textvariable=selected, width=1).pack(side="left", fill="x", expand=True)
    fast_mode = "Rapide · mire logicielle"
    rtl_mode = "Précis · co-simulation RTL"
    modes = (fast_mode, rtl_mode) if unicorn_wheel() else (rtl_mode,)
    mode = tk.StringVar(value=modes[0])
    mode_group = ttk.Frame(bar)
    mode_group.pack(side="left", padx=4)
    mode_picker = ttk.Combobox(mode_group, textvariable=mode, values=modes, width=25, state="readonly")
    mode_picker.pack(side="left")
    help_marker(mode_group, "Rapide exécute le firmware avec une mire logicielle et des périphériques simulés. "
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
                image = model["load_ossc122_cpu"](path).image_info
            except (model["FirmwareError"], OSError) as exc:
                messagebox.showerror("Choisir la ROM", str(exc), parent=window)
                return
            simulation_only = image.get("simulation_only", False)
            if simulation_only and fast_mode not in modes:
                messagebox.showerror("Choisir la ROM", "Ce BIN de simulation requiert CPython x64 et le moteur rapide.",
                                     parent=window)
                return
            current = path
            mode_picker.configure(values=(fast_mode,) if simulation_only else modes)
            if simulation_only:
                mode.set(fast_mode)
            selected.set(f"{path.name} · simulation" if simulation_only else path.name)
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
                panel.set_status("Firmware vérifié" if passed else "Contrôle firmware en échec")
                show_message = messagebox.showinfo if passed else messagebox.showerror
                show_message("Diagnostic firmware", f"{message}\n\n{report}", parent=window)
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
                   "Choisit un firmware OSSC Classic .bin ou .jic. "
                   "Pour un BIN de simulation NeoOSSC, le moteur rapide est sélectionné automatiquement.")
    test_button = toolbar_button("Banc de test", launch_test,
                                 "Vérifie le firmware officiel et mesure la cadence du moteur sélectionné. "
                                 "Le banc rapide dure environ une minute. Le banc RTL prend plus de temps.")
    verify_button = toolbar_button("Vérifier ROM", lambda: launch_test(verify=True),
                                   "Vérifie le format et l’intégrité du binaire, puis teste son démarrage "
                                   "et l’accès au menu dans le moteur rapide.")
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
