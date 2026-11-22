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
PAYLOAD_SHA256 = "1b26667f4b8871e642fc35008ad710fe845bc795b8526457c9848b1b8d8ef0d0"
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
    b"*&q(?jZjs)LXV5Z&E8%fg}IR8ai@}RP)h>@6aWAK2mk;8AprEx#r@b8002=;000^Q004Alb98erZ*y~FF)}hQY-x67Uu|V>buMsu"
    b"wLI-^+eniC{S-YM?17rd8d0+44}>{nVrLPollWq92Dg(ypvb1gF~!#K!?HJPV16yI|90;VINS>yF82cW|NJKNBv;iRWH;H8J#(|d"
    b"OhmD}tE#)I>#M8nIL=veO-Ym#t2DSJK^BpmE?G%Q$g(nLDSl@(ENMhaM#=>xMajY|@@htJpl!EEmQ@;*EFU<Iv$K;dS1d2d_XW##"
    b";+!qX4;8H_k*`metMax_F5qWM{|Q?}r*e_gAWE`%-SL`cWuIK~_p(p2tl=zK#!8kY;m*#*`Kvc?PTvuqIJ+M{{ON0F=j`-kdj9*f"
    b"i&J<v9E?Z&#oIU2%U7?(D{r5_dUbMk+Poa??OdK-Tu#rQUtXTRdvgIVUFVx1&uKy4z5mAP6XzsYCN$?y_n+r^5Z!;qAHU6$G^I{&"
    b"=ltF2`&XymPXF-s?Q0zW$$4It%sD1|(9663cX%4%Q-7a7kMDMNb|M;+1x;7eWsqOd++77ZpLs-!Fi%!x!m{4+4uOxHdU=&(CCy1t"
    b"z$0%Et0P~lUeLxH1y~>k-VDxy8BJ>xCA}$q=O1ATWpG7f7FLCSnOC$=RzZZ!@LeF>>-9-k<ps-qX940df{8YO2df~wa*HIQzLV0p"
    b"l#MHzac=r#R?TK9g@-pRqk<%ya<O1*S56E+8Ou@@2B{j^mjmk#4MYw|y-s3<At?Yz$y*z+_{nKm<yrlzCJ5H!l7Sdr!;*-}^je(;"
    b">!e&nc>t8QTi7+tbC`8bqa=sj;o`z|dIe>fC$p-gh3o8=Y_()X3CnHvt@$DbNxo?O@00JVqD<mjxx{_4&I2Gko0kiJbTH)ny74{n"
    b"aO)rRjrj|L=DzdgXgD5^W-va+U-2-W&<K9zG)-viI|WM<{5@kiOl+M*0N(2f4tJ(jt)if$(<Dl185CEA)&q%z^_2p$PO_LybH>UW"
    b"tq&}Qt;?<3BTvlN3!2OqC4WDuhcAPh=}n)1-L~Ptx>1^O^4(tF)}}yqDZX)G5tm8k;u`_~hU_-t!0DtvNZ`;i>GgD3#A!Y0bg!rI"
    b"Oi*mfr&<bu+qNQI0&0jzL7O#m%9gauZ{65=@(Cw$_v8~GxpO)_BbtDA2g!o9Xtrj!piz}lce-VN>XTMm6Lui(K5j#rP1)U$%~qDP"
    b"4Pww-?sy3EN4=oYvVbkNm5z>{FzK;t1Rd=(46+cFq8QZMK<Up_I`sk<U_)=+o~5y)6Jf^(E9z1-ecF`y8i<$mJE7BvGXwK@<p>Zl"
    b"%L(sBk_=4O(^Iqu&(J_UeTlmLRrbu$z{*9KC0Qh(_iN7gtnkiga7{IMZ>v)LIuVn62s+NgFde)R=;YHzP+|dq{X1bA6a_)g<c07;"
    b"isO2jrqd)#%IVZCXd3r%{Xu~H<SW#EA>|fKBLq7QL?2ji@nAOMC}_ejvqAbnzV5DQoaB89v3t3@(r$w}lvCwcwM2+_h?5+8aKFaa"
    b"h6vS)+e3LdZOCyREWs_2gU}WMifR3JXrY7NgkZhr2sTbxP=Y}MW#Y5|uX1{w(Dif$mWzUbA*@C|B?!Lo#-3bnAQm<XHtyQ!c!o~b"
    b"@X*{gR(b(Mx0B$c>!^MXN`kIB_-aTQS*?~}G*M}T7;@FwCu-GJ$qh{leZPUn$vvjnIiGyUKJjsP<dYb9_aPhY?|;ag0nI`NJJSh@"
    b"Fi9L^(k?0mKnmg!<Yj?wge$=I2<$2_-7d8D$QM3;R!vXHn0zJZgl~bbW6EJXLLZW+erpc+#vI&hc|t)_Q1U)VD|(veEO(t(*>wO$"
    b"A6g1@9;Gi%$=i#I7vvf?ECaqqG;Pa?6tyQl@yv#nEJBAFW2xI(Y}@X19X`h4+|u~CVreSbII9ZqMQ=lNlEmhmVt4?XKV@@mu3YR&"
    b"(bFPd#<sJGZ5l@0b1eq&G)R+->h29Iu=Tr-^$S##Ifyx^$(-+x@vzr6IK>r=@yOGs*wbi3aY0l7cAD~ze<JF4j=y{4A2@*HjwpmI"
    b"t(I9~QlnD^3YLPK6sN(wK=No-EolzQ#Whj(TNry?TzvIVngJV5_A4?TfxvPM@WY!}N1!W<OL>bfu)+ZwHZQ*8z>fL9PrS*;9@t8;"
    b"pTgDN_`vB6fJxv0yUvFpae7wha{hy0g@)SY$Y43ebj6|(5I0I33jm-*4UC;n64ZCYkH_BRj*$9=_fhwo8f^}e(MK4M(}HT;7k<|?"
    b"m}?D^JXq%mu*f-ib#Z?7{GW*f>x}XAAgY$D!u{lM!G-`*ZUqNufnS^=2S|cv`1cO=i35tN*MT3WRk3LKB*spZl)+w<PnNzd>n5MJ"
    b"seWnKxZ)qRH4`^@d_pK%2gC6J-StM~Ywj3pkebcgNBc4KwoC(|VtfN%n<h}(THVM1?X__qB*nC#rQ24e!U5a$^g+5#YWev2ZFfsu"
    b"(OYH0#Yphn%P9~NBxQ>`VCCparcb(nBr(Gcf)qRNPG7&hJO!b~^}Qp*n@@oIc(`|S*O3oSPHpLXwn@X-wj(;MeYOi)6cDqX2N_K_"
    b"`fL!#L~M=G&J`?Im1SW4H1)kH(SaXZvLj|ZouN`5^)$*W9_E`b1#aR?BFsjOAReC7zsznjHC9-?I_~Zk+ug=6WrYYVUIw6`+J0wI"
    b"rDfNTQ_fkk4Cd5|TJ<Pcm4^>>fgsA>BgTCpyV(h}d5P8ze`LTcpX{~#QEpz#tHA{*_-y_@$lYu7NqmR2J|D97o3<k&6^9MjdyxGC"
    b"lt20D$A4=N1G7_B#fE|Re<>-*S7*#Bk#b=SYV``jGPzF5+fA&EfxC<85^;}PtEP6{l<PR98tS)IRwgM=Rkr<m3T8Yh?HD;dbQ&_)"
    b"Dwz~ajph~ZQ<)un$vtMZH|rdrH|mo~pWv4_>a~W7>`<Jfsqf5Kxxgsy23jKDOmd0N!l=UTiIaJiQ%rcQxufcP?XKWsH2pkVzY-kF"
    b"S&$pV^Rb;SgL$4rE<p4Fp`f98DqxHcb1TXuyt?%rx^`q94aqyyC(PC~pU!hutqi0Ri?!p1{AkS{-c^XyH&qFqgR2czDcZL$Upg{="
    b"@ei7O9r!tz4CJZ3qr>rJeBxL#f93}>f9plU?IOs;5;-MwC7aJvYNKw;6pX~RPPg+sg|(%GRV2vs`~QYbn*Q|TfAFw^9~j(!Cc!lg"
    b"A^ag|`Kp}I5`Tc`FV{g%Npb%<r6Hz2v-{7*Kwq~ik44B{@{M?#DxvKSQpT<-@EI>(%2>jg0r5yw7CAij5<LeYm|E9p?CdGQl@|eo"
    b"NQL6D;(~Xe0!jV|ERa-Tnq$65v87yqKtbqG_`@#n&Z5dBu8UdRy`E)22yO*97YvjX?g#vDBK{Y<@5|9-d^E!REvrh5S>Tm786A1H"
    b"xlQE?TA`2o1pf2(#Qzfdp0_{SJJg}uz=D30T-yYEzmKOOM}2ZogPsfz_9q7$KsU!0H4DV1crFwz2og$_)7v7Z8(>@qc@oT0>erT}"
    b"3q<AC_kJccX)KhyfPO(I#dj{RUP1^Qy<})#EZBl9T;NGd_H)S>7Oj0$U_&8R{brM<7E%8erOG=rD%I0fs#2m^q15ONSEGjE5cKj)"
    b"ys^hP;ChEO8%(M=&-3;@JcoP44inHHYn+6xOG0pE>rEjcNYUjk7fz&&2x6X)E?6ouMwXGtDL$|k_miWO)6;!N$?*kvunEOgz5mQQ"
    b"K8JuMGo>$-LBwQf8Z2i~ATqSaDmJPeH<5H5$efq>A#*}nCW9X@6$Z086FOb=mAt9#;{?~kCZ}?gn&Rsur&dv{<zv4s9@4d(0#};j"
    b"%NJ}pV>5Qsz~>%Y;Ts3HwFGga4m|KNp2eNg(S#<JL0IK@GU|4iY<7Fdq?^4Z@182+FKEh7)1M&|1(PA_16Q?F{<Ph`)^m1VELc*2"
    b"zn2DN2`h_{UJ@oW1@jqI%ADrG3Md?qGfIU2xWr68NJkbC8pmL5G4&B-984jCwt-dYw3zt^@aeZO)3b3C<A6u9vaBFxa*dPpp5o}_"
    b"L56CGHgZ$%^8hRLu8-p*-#$F<d5DW=$uf~{Q83RzDJ2lBa3+CT#H4G(Lg*r5K8R-W`_EAY%r6pTTud`?u0RIBk^7+n{!_v=lHo4_"
    b"kZt-L+imLH)6_X=bDL=3(AplyaS|?2^v+(KC;?ICY~67dLhwPr2x6KYz6Kc(Rx*5a4I2sGE@P#y{JW5?Zac>;64aoH7mDPM)F18D"
    b"Q3GiIv?D9CDoG)53L`#^R-;Jr;zX08L^%~x?Hcjg!jBt+)s{F+H5v+3Kgg43OdHvwQbUSCqlZJ7CW7&Xrixw$D{xHaJP351=kGmq"
    b"k@275&G>W#UYT>z_}xM{K_WrsD0%nWZ!QRo7?5{C7-E7UAs)z?J>+nm*EFjT`cgvQJAof>tLvOc1u@MbJV5Usx}n-qj=v86^%n3y"
    b"{rPVQ{r4+H{7HxSfPj|(4=bQQglz*e0q`%=`~LztC5xacx5EEdUg*QtnZ)p7Glrr{t^))5EGV`D|0@DN6N(doKS$svpc1l*!v$@K"
    b"TM1SwRN5YRA+*Pa3C)8FzP4ih7sUDwg;b)QAlm2E9QDq_c)Qb#at2Cl3(mK{<0yHSP~!9u=X*SM;sStpZV(~kvH@=jRu#J_7Xxz1"
    b"a8Be@$lw+{fB|F%af#z(iR<))V+W52R83HkEV-uer7d8M<NhyTCs%-?*)4d4lA@yPW6l$I8|nb8!N9{5wU^9%EU%!T>eSoE^qLsx"
    b"<3E;zl_XZD>`g5JFQI_d&%oSeA#I#Fh+6x^1yzA7a?5j`;&IcFjm*y)Sw0Q3nayldfIo~L+cM(nV-AqoYgLslpZ})ZwNc5SKHXG{"
    b"0N3mG+U8u2d**<$Nw(-|7RhO$&hgX%G&-Kn^7p--o-fIwZQ&+<bek`cpxl_9WG;ex7P0g6cl7o=2TyDlv-5YttpH3rt?sLwl?)WW"
    b">wNoqdUASpdU-ni_SKt{x8Ev91hdPuGfq|6$WG$qL$CXxb@VVr|3l{LF&*5lr)Z^!@u#tAq^pN@BNmsq-*K*5qNE(S#-0nW4-ZyY"
    b"mfkx2ln;=~(>=`_G-jha)p9n|c6H5$g!Z=Zz&P34xPvSQ&-Jd@gwK3!PNwlJA2k)3dN&;D?>bH`X2E(NTg=s>NIeJ@#b<S0UAIXU"
    b"rD<Hyd@NCj!Anmynnk^W-}2;^G$@eo&TEICE#pz<UX%3}h+xzRTH7PbJP8Ze;ivXk)8p{Eic!~RRH<)yRHU*HsybHa0i$Tdm$f4g"
    b"C0Xl_sJc8D?~TI8<t=Ku>;X5X<c6K(U_IuMX#%Wh<ve*zjzFOplsPQsG>8BLKUQpDe>FXBQv&VFX8SsL;vYb;lou-PQG?|YXq(bJ"
    b"WzF$ZEl@S>>L5{Lk0w?j=cO)JoUT^;Ac7bUPuhbtH4AuzSUx4AJ<J(PdBdMuON%8`nfbx8U<kY+ng!Q<Bx&6pDQfXaW`w-47kfqm"
    b"^vlWq!DMoz5w!{Sgdffb*pnJ|lNBECjiXUuz}_EEym6qzW+}^MOz`DlJoEO(=t+GU9E3;v2mCSgqWC~OMjkynJQR=nG&-dAQwO7?"
    b"He3TLQT1v)TJxRi=UB}L$lE`fMB^hq9M)(iDV@ZJlRfeFVDE6YN5$jhknRsRk*9UkhHF42s+L1I0~eq#mdq@v5v$lTWuiRr2#bQz"
    b"qxy=tl0)8Mk9_?#cQE8YW892^f3lQAT^#$w>pgz>CTW2P4=7Uda@3c2q_l8I_B6Z+kS8@qnAhFcQr2tx=9W>jp{KX1P_-*&qnYRN"
    b"+X?f+*L6tC%qyvpI)P@~88GX?<jbZ2M~<<TA2!NIj_UR?)R3n4Y&NppYB7^-le<~585w5A@~Ck2?6n+-qERav{==SEHXt;a?8iV+"
    b"6$X~N1H(NM{Zwf<>=~@CH)n@+i{4hn8e9iSimaHf``V9%tef`~!MkKM<R$<7og|#U)M={28r_XG@oz&2^dF$?Ykhj+(!k!K@p_@T"
    b";6M#77GI4)BOl^-=RQJ|Tqgy~o9Vf0Py-r5n3TsAfI+CcFnTR4y)>GnhiFtVJ+LgQhv8&C^T{3$7qKXCgv`_l#fC+<VbKj9B|Rgf"
    b"fu@^qj%%FbHcrH*@U|K`DR$g_ZP_988|mxf8XbDXZwo$F(`*%CYw?W%)!tPV`$$pY{=XQ;lgvn*SP|lhXsEjf)wG_qcbOeg=jEWN"
    b"W<`LtOs)jgtb|pqnBJeMpEyLni{$Z;bUh^l!$lHBG}G;Zyq*Ng`|;K4qK3x(f8|8lk|l<$!FRM3^I)r9+-Oz+^~i5XbC>Zc(XKHX"
    b"`V8s*qB(BIS|FQQtE+_IUu&~%wN<S^QwI=%s~R{8uL!_Zb%3qPax>hfSfGX;?Z@#fY(tj?0xh#IPQ0bPM8AXI0TK01J`Wq(c2ld("
    b"65U!d#{uFo4lgBcNu-o0d9d$xWlgoT<gK_}&KSm-@}lZ@Nmja=_<=$?L{6hCC%g1M)|$2^S=KQd%345Hte5zO(`69=)sFKML$x`G"
    b"@}D;CzcjzWw?ub8Jf<M6z23NkEv=dWIL~>75ljQKbN8Qr`td)VS`N&E{(875Z0aPKEXRuYX{qwMK9qyfibT!KknCo?0%tW2Et+KQ"
    b"*Be#hHJTjk?|YpJ0o?(%lr`uJb)MgUUV#_QllhT2-nswGuW!>T-?DC|5ctN$ELUa$@B~ku;>vV@D1_y?Usr4GMEgHCEv5#G%i(Sr"
    b"<RJ3Gq^wzf1#`$DU~t9y_e~t&bVUJ$?I&g^F6ii+86ilWq5#xm8y<G*xjPef=uN_pFNI{(Fto|5qHg|$EC~vH_aI=rx`V0SGIybS"
    b"PY)z`=JzqXc*72ssp9UnMN~hw9beZm<8pS}rCRAI%QlI;Qd=hC8hae@1TMc8)UH%sFB0&e5a}Zd?KR=6t7^rH{=$NLepu1=j5AKA"
    b"PwLwf-EllAiAUON+(n$APM<n>M*WHRHwND`ypW7TdmaCxIbfE#EQmnxOz6!?w=3!-z`W(y2H_-GL19Y>AYf8)h!xha>nPP992;b}"
    b"e8K~91*j)Z;@|~lT*ON7eujzMb{?f`!I!GUlx74Env0gU=OIVUOn!%?3z<X3HqNHFDK`HkG~mGd&D~bG^}WSrBEQ}_93T?X{>)lL"
    b"zGb00HRxM}v{RWba6Tc%AJ^Ej28|D}E6mQ{Wid8-9o?y!<gIcx$MZM~`~Qwdr<$m80=Kv_Cb{DJq($kNYINJI`9*JOxTKxgw4n7R"
    b"6~S~<v;lx{SV#83o9@p%$TExGu#2L8Ny6y4(XBKXP<vD&j<9#!;IQ#xeWNH}g{c|KmqF@m09R|1O*dCMR7x>%>l-W0#s@wOWz2wu"
    b"4K(EbUO?nu>j7^=q}^>y6JFW_hN<1U^{S2m;&I06=j9V@7d(GK9$`C!I=8DH&Y!46&o);^eQKQ|e5x%fVxyO)e_A01M$|eH+atNo"
    b"RDn(B3kX?X@j__WLV>S?!yG>>9f<$=`D<GmVC%KBy4SC8^lZTE#O$_KQx)h7EGj0Xx>Fao+T|1cFF2(^m4yooIlyDW@MGKGY~n5T"
    b"HAMU~MC$MBNW5iIg4680p^RUc`QQH`wa?-WMx))JQW2^;!`5$I);G9BV0NsIX_eAF#+bzAR6-xLEKP9I0Bu}%jj&~qWGQ1S`Bv8M"
    b"$O~KCAng1fP)h>@6aWAK2mk;8Apojn(ZcWn003bG000{R004Alb98erZ*y~FF)}hQZ*yc{ZDnn5a(OOuc7;=6Yuhjo{hnWO3mLPw"
    b"xN(wo>yie>S{Q|vmIcPZ1fy7IN7Rv0Np3J>|9z6JIQEuq0%Pmm>D|-4^JoOihwC4~ElZFq3~nfL%~FPP245d;gXviq2pQx=qwI}F"
    b"@C7&InF&d9NJPO+bVsCCAX3m91f@mt2v=p23yyH}9g+=^F_Ds#Ksc?pQf$w9TS1E)+ql;Qvl!nM8lveeT*123h@8Y^*n!3tqeOSZ"
    b"pKMf8La9Wh+K{A1PV(5v{%EuJ@<jGt*4gF*c@2m{S3H=xgHJtwULnWO7Pmr{5QVdGIGL_ma3#zYs>3ATlTyKFZzmMe3=cJZSYyU`"
    b"l~V~y!Lus-CSq4ABzVlUK0^r%77)(O>k{72s~v-PFz%i>a5epm*vfZ`qo2nvz~s$341XB{wt~w=)#K>mtzn$Og}V}RdioBo%YWX%"
    b"aa+2^oOy#j*|-zpz*Zge)ML`?jEk9{&ak}TZpYiUg&(Fbcqoz3*dA*Eb@I{O$@#fcsI+7}gOuf_r(2vm0ZcRVbNp@OtHCqL3mok7"
    b"LJ^rMug_5krIJ`E8mEHm#cS0cHhjJhgVY$1d*dPW@0e1y+Wm5Q1zBG1Ht_BKuJ0dPIk4)D&W(3q7&_Vhf1Eq%Thj~c&_8`^GEX}9"
    b"8&FFF1QY-O00;m803iTt7-i#M6aWA!OaK5M0001VWpi|MFK=^mV=*!^FK=^mV=*!^Ut@1`X>BfJaB#&uYjfK;lHdI+U|p>(MYJr*"
    b"k2rp%vU8cO)F!*BB$L~!Oio3Uki`u}>PSkK*3tg<>&A<Ck<#3kW6i`Q9*st$(JwS~dP+Wj{Lg=!yiX#UmGtCYOtUJPCbYOFfBE?S"
    b"<ZLiJ$%~UTtY~rYA4wLa%b1eR*SsvF(Re(G@-mqZW*x0gR?X==FE&_LSKfx{V_qcHY<{m5MzbQ%a=m0)Rs{`>MhRdLR(YY9L8~Nt"
    b")Jv)v^o#Eg4o*+W#{{sWQJ%#lO7rLkS<oWM<B}BlGK*<Us+?3aN-`Q2w5&*yRrHY-1M<t8kE9Iei<FiGst{I~BHRs$lgFeA(*gMc"
    b"9rI<iSXSiY`}ZVNgOpE670s|8$?|!Ug(;~L`1?rac}&xCZ~z#U6<se1vV<Wo&nFd$7Rw38j@*&6m&3D{H@;>eEhmd)P1CyZ=<?!X"
    b"_{wOVmC0iU)5F$JNnFhk=GA$?3T8BUoK;XVzC3RnV_JlBT94rj`$B{LLIZnqZ~#lPj4JXAqs8+9fk%Pny#pZl8k%C&L!PH(23=v4"
    b"X_%Ij7q9XJ(2rMP7SV1`fWb#JJ;c8^subao{vEG<ErubdWK6E*$B9<TJ8loQHM(DtIdA|hIldHrykXqodMciPM8HJAl29tARc7I$"
    b"oaIPdQ3+*LSYW|Wn{TnqGUNv}WplK!>ehU*iBj4lY?(ANBvaBo6kvL!pw+U-<d`*Cc&~5?Y)(@^jp7s-L?8!4?8bm78{I1W$<Lo^"
    b"@^|F7cYpf=Sbcc&4|`02Cpy;<MGHlL1^z_qHR_Q+k*;XdhfldSk|Jkgq(~Ievh1qwd^#;@6>w@kfjFT--FOwIOYyCfuqK|`9|;J7"
    b"HIRgZ1I{=%>2b(F>s@7y=n2cJC?Oa1HRHPBO>>`->eJZjmRzbvk~;VIq&vEV?Izlska4fqBS(TMO;ED0VoA66rN8&~pb2T042;xR"
    b"du7*h_LCa~IGV4*jnl~43wq@ixT>V)Q0Km(<St{QxP#bRwG9oB2YxKvQ9;+_PcU|TeGUCV$kPceioED{e#^?`Vv!dWDj6nGU@ulh"
    b"o^~t})YR7I%87mtBAOf>5sf2E6twMK&XQ@xl!3_~=3q*UNtQYy|5l==%Ne0ZZf`j_;Etc9uI39M`9*7XV<FW>>V|dl&E1)<CS5)J"
    b"w6*2V&?n`K5Cn;U%hoLyh6bVWBP|11{V*%Ts7ipgAiOv8hdjmN)#9e^6c$Cexdp-m<l>$z3c5=2W%>MkG75<K|8~o}DUnk~6DCwj"
    b"R0#o@(g~Us;ww!u`mmg8EpALXn1*FFNeb4-tmcXX@Lo}_sRhVzHFCbQJo^_da;@ANrg(gq%)$~C?Ra!~IXb%>Uyhd6U<?;I9ZSJQ"
    b";R4oxP6Ykr<_=^<Ji)2f#S7q+ViHqR3K*bZ1w3H1QlUlp5_kFDV5`M##3M4z)0h@L#V6N%&AYrDluzfB6%3+s)d_gtBrmV8AHaqy"
    b"Ha(L$^lqypruig<9g=5_y)|AIWYIxX^SFd%ozjAW$-~IA4<wks0cEw=6Nqg~u$iN_Kh!753gjZP%GILRD)zz$FfKqK<qMi2y&_7c"
    b"37FBk+~Z?`{OGX0i!#8?5vD;(S2X=S>(osRWb__rFEbGkz)0X0K!YHRV=&{(;9*k%MhumJNi74UoDM=;2b%zxJ&1=vJPP8mIX3VX"
    b"Z&U=2!Go&X))p$xq-&ZJ!YHwg5X4(2ItaoliAZgJbB2v(Vex`wV0@R~z5{2Q60n2oJ1b#5+1rY}Ey5y9Q!veE=BHH~(@rfbO*2Od"
    b"uy1Sv-%-gj^rZ#jSvi~z{yh$k@efB>bgzpgWx4_!*8H9w*YKQ?`M?gHAC_`Qn||jJiI<f{<u=QY!(a=PphuG{=>>2G;6#Y;BL;X7"
    b"hgCR1u40zndORA^p-H+!Yz9J*31sLczZIB6eH@pd2t)5;>%4wnDGb+C1dPVRVT9(oiLHbFEn#iXqMiW+A6twg37d>TYqH)k03WE5"
    b"dad6l_vCyy9J*7tx3<Mn+)b&!jlo}&4*u<c4DT?+JMP5TgZnoat~<<HL4h?xQ|i`6U2COyRyBE`djPl4lV1n`kW{dq@ZX-oCZ>_O"
    b"DYmuZ3yXOz%lGDf*Hx5`nx&FKns*OPb&Tw)G%<YeIc>^GR23;$eq(SKj{KxBAM7_<O_B_uuyqA{&SbPc*tRd6P(#nz`KC5&CWE8U"
    b"^obxonjn-#Oy>fbY3x|mj{RbK1?IM}TT3~h4Y_*&kN0C6OMd_d$9Arj9%7a+tI1m1T(WFqm8ltkk`z_m^_Lq!S~0*Zqv80hr|)00"
    b"0l1^1Vb5x}A8hD49(t6?R#Pj=oV3=#;V;yq?VRPR7pd>p+WSU(XJIjiAq|@qScHcU@NL8V>+x{EJ@<$9lb7kZ(QI;)j^cz_d5*m1"
    b"=Fr-f$;{>i_P`ar^sIPYeTC~izPRu%w+&8fX{<6Ly2eNm63wBsHqF>OPnQnX#@o7H<43eo=#%a?a-V`M!fK}Zg)16Wd2x$I9Jqzd"
    b"yRzIr8I1)`OvPb`wLinZ@-lXOGo})xxdgVInpn-sJYc=Qh}5AuB5UP{5KYQ3?O)?8)&cmB&&eO4(VcC^qg|w)$2D<-GpspNw;wOT"
    b"497P<B60^|%qFObZGO*ya|}z~fHPnlrppP;v~m|*JMmd2|DxSq6AFVU%}c0vtJ(HpZT54I_@-rkBVSeeWJiV+)gqA0Y+}EDdh_8e"
    b"*)e@lpz)A2HfR>7?huMK3%W=*4KwR<L_nd#Hf9ZbXh4X!<_Uk*CrIL?1m?_OlhC+14u+51CS74kAO%pqpfm(?^3{deS#2e){aES="
    b"5G2F%mwwHPv0u+-laFAEutXAdO(utzvw#e}5h!z?TKmd1{ynCNP|$)9S|MoYhF!+@y;@EY)4n5T7!j<yzYs9{^*DBvkj?rV2Y@~q"
    b"$}^5AUr0^dxAa6A-PZeRN9S=<XRBYoFIUqn*A})f7D2#(8o#_(0kByPx>X!H>|+@4NQ5FjR42H%i=M7C)IR?3;oaZ)Hm;o<qHHe1"
    b"EfMAWI3;!KuIbFaCddDE3{J@Lr{kV)EasDVq(puCl9f;LSjiO!ycXZ&q}wFI+jT_?JQ8I@U<aZgM*hiU0y~Q>=>IHfSxNaIycdbW"
    b"_TT`pBJ(iGy7&?nk5Ry*CNJ<~B`J=0VkJ3bhZ6#fIQgrJjkbBdf~kbZ+iZ#E^Dv9w6pv+>gJv-86E$<)ClAZ`k!>|$8sy6~#qO(b"
    b"XWyN^y7_?9$7nV-J^yaEWGX+)!KBY3XvG`fkxrJMU{NPvq5ny^8p&FiYX_7nQn=GLE?v`TiH^4%{L(*onye7Nx;YN;5LVF)247%o"
    b"Pp?GWu!kONW4c{x{W4z`;L5TQFTS^Ge%+jsd<dEcOkP@a{YTGQ?`dAZ>H~3(xKsh==Ur`?siY-x5W%=%X)J`|c#ir2z58xKF;AcX"
    b"X;Muh0L$#X7x!J(9ZU(dA@ZsC?76Xn=FRagTZJiDa-aV4=g$ITTTk-&+!1va%Ev)Y!!0~MSBExQ<&amRdH&PuW7!=>yu%d&<0a$o"
    b"K1GML5u{mA`lH)J4te|cU)v;rXObkP*<&^9*bJaJCz*$jf^kOejPrrzoDiOR^8CzOawvGRB6CQ%joxK&VacAiTPr3ia#yC{WzB?D"
    b"h;w7#6a3z1imWx`2YqVd5Q+uI`JBeOn2_Fv&{ogd##OCZuwOJ7EEe;QhP|n&P|VkLDD$KA$M~f*OW*@|c%grymg1iU1x-B3OuGmx"
    b"5|9wZgwL@KofdY%lPvId=dm%ZyZE*m^N_b_$D`hO&gnKnv%={uRX#rrfO-^AR$mnba=TNQfo|^eq?Ty0e6I6#zzEzj5ANB{k_pJw"
    b"1=ayYjrOB+D6WB;+QdYnjx})CaKrz|+@!lY4F?a=@<;GMU?LNtiA`AA(WL|%pfP=UFC_D1{k*k=XnnT9V8NeTIrt4&UP(`N{g$A;"
    b"mYCCG=7X|^HRo5A)n0Jj)ADuM;o5w;c71i$5Z7pl>RT|fI3lczIYV1r6?W6409$WLF=flZ!paC@r}&=!1qh1DUNyO*yb`!ic=qC("
    b"r7MXOUp%kP({vL0h)~d!h9#YFlE+RoV_Bj)|6E~a8s|-6gz$tqlp9zzVTozBif4%fPvCh><f*&{==wU#pLEuLnkB%T-9y9V0UuD9"
    b"u!bq*3mq_90>cKJ$?uG*`yvL|Nu!_YdVi;p)z=Xp->SIva$%a<*u?k5Xz|&4aYy^ee{jH7sG23^geNP)GNqI*Ca6TxuC^k5b1}0p"
    b"6X}d4Pk#XWN6Q;LB_lj&*%?N7|L*Hs*ZpXT>!V9?C@2ccVAI93GRWY)9f1cl-=jSC(9`uXuwAQL@gBKLq}Y_Lfd)AMg2Xec9(jN@"
    b"_|e>GH;b)@NO*X_T2h7->$(rG7$N{X)zR6-F~DjIk62!aay{nY6``gXApMz65^u2d>}~5L>nK|v83~VfQO4l*G{BfOI#{Dd4%0jc"
    b"fGUy_J1D3adPI<zyU9U{779AHK+tB+CqAdAEDe{((LQ~7uM{J=BLIc@IxMAw{E~-I4jv1hG%tW7DX<^x=M>u5Ao(fxQv%A0X9t6{"
    b"7U~4k48Y}y=%NCNNHY@WI7kVC6uiEe%m5P-;@EWHh`_FzKFr8aTP&K^RdYA0p|t1YL7#mhA6q9%`nI*?YSK^Vtuq&U`559&V!S@;"
    b"@YpE+Qn0n<T6#}Kns#Mv8M#3HVjgKzC&smAI`<X$Q#_bCRi=;^@c+$#G6rlJ!4)K$R+nBPcdx!}>{-Ym*WbUpkWGV{gE~@~&&}<b"
    b"mCobpEcSZAj`y0|Gef>^e(4v%A^_5~-p1gb!JGkiv~j!$`S_LmAxiHi+?a<qU^zly>eZMA#7>&@^cV#i-n)9JQ%n|?g#Xq7o=6Jj"
    b"*-H)KZ2En+Q)M^u%-xO~=5};9EI*t4Nl*8;0BsL!S^Am5B5zo3oDA-j<ey7a2^6*nMH!nEEX8|Kp)lpQD3A!I2xS^X8tTHz7m1MK"
    b"OXje6>@;PsGv{*|iRc%ui{o}mawwI^WE|*26pX&b7HSAwmWakUg<n4YCY1}Dh`K!j4t14^Naw?{9QZ(eLbqF5StKc0<2*yvg_ljD"
    b"S(pJtLA;QS<?0(X2Wf75GqmwBJ^hyL(WGqryrh9`8d<KT783v>H5ucf5o>5{=uPNq+dG(BCbvyflDeD}!?<ZWveBXDQuZwWvYskN"
    b"`27PhI0l!BU=)i!nh+Xrb(cgU$LI*ghBw<xe`*_(p8@dPN@As&HP660j+%$%554n4!<tAu<#_ij@s1hSunT4BEiW85GPMqh4Gs3h"
    b"=%USo_*<TxJmrN<*XM^nKIcJygzR8l2I9O(;&>tv59AFM^Tef{+wjq{;$_O6S_YAi7!P+*00hb#mKJ`J!pt9*RfYL>Lb}8QkTxR0"
    b"ip$+yuuAC2*>ValOa8>Alf37KQ5trp;|e1W*@o+vNS`G}tUY-z7_q);idb7u9l&<e7%(h8+_8`{La~dQf(m~Hcb!cf4+>H4!;+v="
    b"f%2XQO0e>A$u1R^DCsw_rTHNZh{WZhojwwy+UGvhLmo!(f(v-i%*U7Gq3bv{fj%@~8xH+GG!S(7H7Vv#c+qj1q+n>4Y}d2%pcS6v"
    b"EofNr3nAc<P048Ytnt|u^lI;`2iR)b46pX2jbC!=4`be+GStxyQQN`ltPUtXK0iJiGKAPwJBFo-q5!vE9KYgg*^qeZ!G;GR&gl5n"
    b"@`f8;6<SemzK&#|;s@QdLet!bq?kM;6%+Odo*VzeA)5co{q_;Nw<Mq(-U&^s-(J~=$%Jid=L!3gggXHO4TMa@q};vO#d@qHVWv3r"
    b"Bwyp8+{xYDJr(Qvjv&wu7TQNW=;{)D-pNDAqX@OWRHc3P%1^L<?k8Jq<#R93!Q5fA^1gmpwvV0`CW$b1c$SvD(&6Y%T$>#-ol!@q"
    b"8r_0YFn7Rcy!NL*0=}Lw!i-6g5#k0R+6LUymUBz`eb2>5PtZm<H0ar(Kcg;K-xw!@($%rOJ3a2hK!gh$gm$2)Von|?GPKteFp`n5"
    b"R<B<_x8wWEOqu6KeFMEM^Hv^BY58V6(X2t<S=}2G&|b;>vsO6##*lW-WgA1y9tlVM@XkJE0~22$rPqlfsH{iR>s4vne#H=>3YgV!"
    b"Kn|#EH8IX>_qPO2wHu`(d$&#-z1EI1nzxB_p2+_0(O#{R{H=nWJ@hqE@B6x3ZV6JZ-Z0+4n05sJM?$eOY>Xh%2YHvM-xqqvxL4W|"
    b"=)m(l2@T%cw&DMC_*o0hv_)pzYz5|t`)O|^G58}4PHIC#c)?9`&^-E<(Pd5q{Mki<w#BL48JQ#^lEX0#yy3uY&q(GtFcVt$3}>EM"
    b"-FC+`S+{emTTK1k+`YzuSl5S|r@!OAj(p^fGHzP8%|g3M-L*>o+qq(cvT$_y^5x6R(W?f9!K^*s9g+IdRh#Tq_^WH-%~G&#X<Zoa"
    b"-#M707HROVb_qu97ZB8&_lHZ2v+#JyFa7ciJfmu!M1?#jzwa7jxd{&BL`#9_4Vbgqwe!%_(fOyhpMQJ*g&&^lfxSAb*3RhVM67T9"
    b"Hy*aDw(2JVY#`RJ1K8E(<^SE|C_Xe(f?;^Po4hQW%Ezs+>#KiecVSfd3ddHd;_S9@G$TYKetncz7s?~M-4xM&E5RYIy9??j>SuFo"
    b"Z%||%8zJC3wDzirbea0#TVJu*rp+m;$XwXhWC(WB86RW|Q%0!z&mHj7Y1kS^goQTETj$8lP|VQA+QHK-1cq<KUHl@>_F#MPzfem9"
    b"1QY-O00;m803iSjWNE)43jhG*Bme*&0001VWpi|MFK=^mV=*!^FK=^mV=*!^Ut@1`X>BfZc8wZqZ`(NXdw&Is0~%%5&DwIG$p(Ad"
    b"HtiPI7n<(j4nZKu5*-tjB`+x}@n!ShZ)W(G<hB74ku$^LXgE(Qzx=|^KfU_T!*`<Kwc-!omb`AoQgC_9-h6uZaDFs>*vN-f-g0?w"
    b"-IUvkvqq_6mZn+JD6wYAJqACb-fUY|RA1Al6DGOhZB|d%1^`)+Z_KFKwv&MRBAp*kFIn4dGI_NKF$h|z2|YU%Vm6X@f?sF6&KDI2"
    b"igl^7T&{VksbC8v6SZn(CV5^?7{6(Q(X|vUk7zIEGZaHF$;(nsSedtZIK0Ncy+yc&kP99PsM&ORCG6J0_*#!c9fX@p+D5M$?5GO!"
    b"7BJZR5=f+(sGZ7+R#szFOP;AVZ?~XfH%upN)n%fl2OgAprgkuoIq9?8<T9@+Uiky;;mvXN(H7pQ_}m;nJbgFm!b#bC@fp1m%(9yv"
    b"Vrmh)2vIG@^p`#-TSRk`e0lHigs|5_a#n1%M)f$NwE<S~iWhCB3U<m8XE><oS$fG%Pgy!WSf#09m@6f&YI~Tl#4msF!0pthr9H=p"
    b"17QrcwRWJs|9#%hBSy&$cUmC%m6h5Uw3UmdCypqvM6Nas1Qj?u(ZsK0j1zYCsOmc3DfZ7~(<okEaUDz!*@9n*nkdL?mMpn%;!7Wg"
    b"KcR^1*Hbn-SWHj)6khDTBvy7LIOw54<UW|!CF2#4e_tXq|Bg@=5R>8CoArl%DXr@dSNKDQb9EMqra4a!R@3P;olW`lFj|K{%SN(9"
    b")Gfc_k_kAg=?Of3Wsgp1CfLtxHe6+QHL>wRTppsvF2qmI*w4r8*(D0=qpF8T+Pr6<I#w?DO-7Q)ycJE2)@c$C{v2U)5s5aK2|JPs"
    b"tV1N$OaQWJvLSHMG%cwD){-XD>0{8w^l;)iFSaW4$t3YZV&IT4+9ha6F<8g`B*+Qlyith64|_~dO-V5B^B`rCc-F@)1APWwwy||u"
    b"#K=nj4iZ<yisW>oQGR4-iHjbwB-~oXxG40ZktDxGR(|YLW5kyXDe=QS3R0US1vO0LwFq}Q2%PZmAY+FNh5Rd1&9c4DB?rT?hmPP@"
    b"thwyLfC-m%UO8~gX_<pr0_yQW>6X;%fJf25Hmc%$lQl`Wx?E>D2-nn^(qfYmz>YPe5RLjIY#)KA$dyWFdeu1d#jfSL+)5seFxLle"
    b"#qDo9c<FL+1zF<TqW4Gw@%Qs_uQJ`kW$+r`k;%W(h&X$Z#Y${+9{ui{+t<>@H^z+Qu-0$MzQs^ej`PYzEBRkrj$trjQ<rNU6dPLT"
    b"rg`zz+944ino8goXc^k3_{tVdE=yC#!d^mwuq=m6sCIR+l1(lC$EBh)(ynZw#7lPm@r_<}<ckJfF3KCM6n!lLb1Vc`Gx)_qG{d@a"
    b"!aA6DG+*;v&FlamorUN@x~H_TeM!H9(EDS8GEK=zh*~L&St*aWHBy0qtJxh=+|qEO3GV_*khwD?oyK<-Z&TinRYAA*g^dQxw&vwW"
    b"Ha6s4NZtkHksQ9ZHMJZy2DU+%PuR^4e*v%-s(?bU!rv7C0J7Sy^P(xk68YjOa;XZ_QbEtLx)x=-3P=EHTRKGR&ZN_iQUjM*biz|q"
    b"d7&X_XPQt~q%bO0d3_b_t=j-V-4MY}FKC-KuOhPNhHS&7Xvz?!Z4*$~#ZW@BhGCS1=yk5X;uiGW4Fw>$ug?t1mdZE71pp1%z!bFt"
    b"k4`^ITbY}h+I4bJn%&NxLx_uY<khBM{_bRSb&AU$+12`-CSEUQ73^O$^-^4AZL?u!xL!kH{Ozht_~IQPBS~O9i4RkOt#%_eHV61F"
    b"3>2JRj&cgpfvZXS5`|^V9$})AYb*=6rYdH?HyXQx0A0B;uJtDrVp2p^tzR?mr*d*yds<CGQ(P3nQ;SIZn7PHwdpxnP4w=H-to4}G"
    b"q0#|v?r;(3n_bNLW``>yXi8w>i1EkM;w<E)DvwhY(mO~>pfrNb2^LAyf$=8x>WYY0+Rq_6Cwde>cMiG>pk%IY6mqwbGSiOYlF}qV"
    b"nfAoQ&e7Gf<h3Tz_8hGz+ins&k25(${-@CWWlPA_Ew-?35P0#Ym+$`7lMW&8&wf9Tyj#1q@2@<E&p@X$D~8h9lS`z3<AJls$Il4%"
    b"!ox6QAn1>C4O@{9{2OOo8Z!Um{J$Sw0@P$gO{GDd2faEAO6u2dUyW4bs)2%OnQb?qGENLJt+NO0{)$+17)djcwYv>Zu%VqzFZcP`"
    b"9xvPHV<R3GShlh2-l6&<jWpdPI!{HKcECW>4yHBTS16&a(jA~vMwv7#xz#33m%Tm-EJ<R{$(B`qmDmhKwW+Oo4OiP|qFZSYxz)~1"
    b"cac+4`bu0Pqu?m>wN3tsD+9<2n<WI_yy7wnvzwxBL1JE&iOX$tE_BM2^%9r=h!4W^q7@x&fYVWLq!!t^YtKysCyg8t1gzn(J1((="
    b"{zr0j_Wteb?CituFW#LcWV0Xse4o90`{68m@#pK;XP?iL^ze{%qU6oMS6}}Aspqc*{`lt?3pT;bx-1%VYy+QliWz$B(2m5n?MU?P"
    b"NJMrdVmlJfjzS|5fsu^ZSBah^A_EJ}L8H7ukdcYl$i%?NR>;&GH+d&1BE1~svAwy^XTCjobMEtBFT;&yy^)-^KjRJZ-7wqfT*r=D"
    b"s6jS)i?<ZUHk11l-lEg278Yr7><I5i$Su}j-!8f$w5R`ms6`Sqv1g`L$N8Jy{DqtM%v*P<80mB+-ivew7)3e*+ZXAmv<@R371=J*"
    b"QLP<>CoI>4@Pu`GRKeiQcBYemP$TRH;6agai+Y;)PT?+O3(ktFR;_Fny2GzpYoJ#30HLGkmw<dNmf1pLo#Btkz$ggBP+96I76Pc&"
    b"9q>d1iJm@wV$aUNg9>-RJ-+!EScjonY@uT)nr+>BNv>s2Gyv#QJ%S8wiyUU3RM#@v&qil_m=4K)HiG_$;_gu;YQESmu>+!;+M_F8"
    b"FRHIIhq#u!KCxFOpYYu19%LhKc*VfwR?yWi8>yjmnR1}m$MaXL=`gbG=q|<HAF{V!o;;b&2UjK-A)-4I1YoC#&(1t;H%{wx(|Hp@"
    b"sNvjw>#_txT>lcnY(3et<%B^yywi6L+5;zJT`WCr=<lw78KO0R8+~Q`!Ec1-i=h7gcgIe{?-V~M`AKjS(x}n|!02XxP5@9vQ#JBr"
    b"a5jK}ZL;9&nCD}m2m#CCGH)A6?KD94w9!zF#vj1P`s$HRb-ceG>#IkX5Buup$2t{$vz^{2Nc?qRUpqarI%uoo53N)Ep*1~NJ)izy"
    b"pB=S!qk5$#FAVmBQ11^j@k69`CXu*N98!MN$3k;KM~bBcvHNyu7m?YK>)k%PbwXUEmv?s)7J+6%&=f%9t{8mJhd3BX_gk><aU7O<"
    b"i_yMMd!As!<QE8q(1vjcodt*8v2>P9wYh8+D=MDX)sB^0De5b>sPg(N4SX1dinrZLURr(_i;vhxKuH~V6{|TfS=}(5Jek_97ft1_"
    b"sW-A|8_)wQnl%Izp_=;0yS$bt(=q%s`1ce1wrXzWkeI%mf?IdFWFRKjUr%ZDE1REK7(MVasy=s69C4%s<Ia;nSWMNhCo~5yKP0#g"
    b"8UU-GB#dr4VvvMUxlc@Wr4hZwZ{|w#0-3sxwD2dcB8W4&olrnoYEJfx5EPYAnN+4VrI&*@2Hv+m*00nZuuVtUQq|HEYJO18fP8K?"
    b"KqVyh-!rtRvnk4oZMfrh=&crh_5Ul~`#(@i0|XQR000O8001EXIyUXCdjbFemj?g<9smFUbY*jNb1!dmb7L_wGB0m)b7L_wGGA?F"
    b"ZEtdUE@-V(YfsxS6#brGaR(A4D;cFw3DFQ~)1+w<NNCffNeopcxdn^FMz#ZGz<-|~jpMWw?d4DQ^?jUk@3D7x;p^GQ@97CGkV#BG"
    b"m&g>IQ4~k;>Fgxke>Y6INGqaHM4PvQT-5|PD=>;SDJ!a`M97E`<RK3Xg;XVFDl}0pl|WL5HtmJ;0&jbccUUMc@+c}elM3gz0verb"
    b"e>7DvtBAawUJ{9L48!?wG_-57-dEC}&UdulQ;@pLx%aA@Pj|4+>ymRdC1oj4$`<6<<&1O(nnJ-T)?7TmV+4BX9vmGx&Y4MaI90jB"
    b"KI!glgWKyJk0dv{$LHU1ykY#Fc~@=HP^GSk7No{z>>X7kW$aH2HapNTNv{}|P!oBh<Mzf0*cL3f^m5#hszH~$y`wXT+t%dA;WW3l"
    b"+A5IsE(YNoQ#eS1QfAG#fY{@@d{C~W+huStfx*D+lU|fr4&T$UM;zNq=Pi!355pw6NFd7~K7_aSm~_mZ0W0mcM9>SXPtThNou>YU"
    b"+EScZZYrcv9QbS|QR&c*SOCBzn5={w9<d$r7Q}mvVQniVhRGYNrE{0}VzsemscXUSog_u0Ka?7$C<GVr#y3V8Rg_ekbqOE7yg#*S"
    b"+elVXtWHP+_jT8e!j5BkF#Qf$T!jW?a%e;~FR{{S3=rR@;e5kfTi<J(o4udm!dzlu_S-+$cEA2>^xI;KWFhemwm{Vg<~rc+pWPF^"
    b"<Ftf(K^4CAK6`I(>Ai+B33Zxva(H_36!Wzz{bQmQZAkNPg>6v3D9Zn?|3GItFm^)B^FVL<CBSGrUJdO%4)aH@Ri@t!2JR<r2d#hU"
    b"Ur<W}1QY-O00;m803iUGBJCg43jhGk9{>Oz0001VWpi|MFK=^mV=*!^FL8BYY-whBUt@1`X>BfWd6ijRavQl3e&;C=JPmD%l4yIA"
    b"RV`B`OSI#}mQ<qFFI*OCI0K4U&))(VN-UQSkfY=TdCy)f-3`niNzpc|Y=J<dyV2;MuR+fFZJ9B<lI%+6*VE|*(=w5vkt|xt=!;?D"
    b"eW)^HS-xDVNQDVI9gapvVHvZxAFhu7`Qd_v#z<?1obz5!rA4kS3-x^wY9p)ftI(_xwWz-SZt|=e=cc#RdCH2=A_?=;H}JJ0G3BDr"
    b"c_fXgXEycF%CuOjMD`q;C{IDM6pK96amCC}I*LTCrATE~R;wRj;v&zi&J(YTE;AA3Mx_<WKPI=60lU4vz8kRVuWxT|uP-Lksd)GC"
    b"{QY#m7NtsJk>;^X2DH~iG7GiJ9XAt&+KN<ZS+RS2emm{;dQk$VW1m2k3$%66R-}K{WAHIn7KV*k5OBJj<-?FJfDhQo<EzQ&=l*~N"
    b"{QUE&xPAY2%0@rEJ}Ug$>&yOtc+{VOe^#-~naWsR*rBJpxFjCaO%}DMPxov;&%z|X2kQgr$D4Paa<a?dD$iuU-=qDpTrwe4rmPTw"
    b"k;&2@jgD6qQV0EEXMLD2jMQs60H28D_+6M7*>AQW#abC<WekRy&ATg6p5$6ALM@g$OeIjDE?pYD{O)qCs25Fo3|IyvsKqA9!?>lk"
    b"TGA5x%b4+4nIZ`{oaLG&G7H-J_1SpbOwwJpxZp=iTk5QyN}_lG5rGHuQtKtFYy!%BksDZS_|0}?&f97N!`aCkNVO`!&c=c(ng?Z9"
    b"0rBgzFpJ^e#(hQ4(D?&f!ddVyI*N(6RBj6!hD9N>*fZ;pfpFAS8M1JfMa{<8yck0E2)cVE-1sv)v`lj=hec@vVBc~vx=(*^MUf8J"
    b"gNp5Hz*bV-uPj(~Ej8SeDAc1&%pM<f48CJ)$G$r^{tFu&ykgk2*HQNxY9+&1YV?L89jYvrkHLcfmW|%L`7Psp_LAhcW;&Z830d0g"
    b"xx8er*b5f8Q?cV?HtNH7I%{WNqB7}3&K!#~&&e^M4fC!fJPW3&uef)n&J@zl$&VB{RhZq&;ABAhA`N7WSN*4Lhxxh=lTr?CE*2Xr"
    b"P4H^K_(I*oNs$vRA~#H*Pwbbmm-~#T>}CQuQTrOY*GiGFH-O*l@&8T=LB72nI-!<Jsbv;PffWx<5JT3FY_2y0CLaqJ$|{_~$d*t|"
    b"!Dh}3ctV$NVs$T};KD(xEkn>HH9^a1F@#yeogLHO{xFAd47gr^$wC9wL(4Gjs_*2^kbI85;VSbGOQ>*?1Gf!qZ&u;x%}=~PT**hj"
    b"Miz17UgO=KtGB`*FjUJ;04Tr=SQG-1h=qKVQE9_PBFE_G1NH*qROj~^$~w*X(^Ye5*J=o+36d~f#36ej&RlgN;=Htw34jzu4Qq3>"
    b")`sa9m=3V~XV#4GbSd#Fl(8cJ(ylEI#o&E>fj~QR9R1`mTk_nPNL1KoNJLMZZViWcTLJiL2E~v6t|IQ8djUww#}k5{A*OT_1c)Sn"
    b"D+iZWacEVZ9j{MEqhkUcB3z#iks1sS7ZD39A8i0$mB%W(AM?^KkN(E{eQ$q46reU=DxE&SIr$lLVBrGsg^Fs#hPthCI5`w73!0}u"
    b"2}o*Kech_}j7Olo0iv%@xDx=CXaAK$A+aSc@vG}Qar^5Pe{u(guq7)xy=I=pymPgf2>2Zl#?k;N3c;P2v@9+?R12*vwNGbOZ?^s3"
    b"UppAE1lWKg!LX1fy!$`EL3hlB@c=~Ix!IHnTCahaLjZ8W49(JbEU0^wqV+0qIEKO>VG6<Vk%9jqYyt#|eVkbH`L;Rte`K~Ee|_;H"
    b"2YK0A={$qoSCebJKmjfx&ZpDKow)pPi<bowT7KDo`aTha<eje%07s+}>^J`T1T~Iv2xg(N)Oy@9#Psg+`q#Vf6akKkZoEvwdo$jK"
    b"$W2`$_n2|gUqHqc)qO*%rZqk%UoL<G4(#q{=#mUvsKo4Z^3-*Qssk9_Nrcy--dt9RASfUstH&|VWR3xR<WiH0NZBLj6}Z3a7R}9r"
    b"GCTPT(@_iZyBjHsDr;ir5+G0TgT_&5gY(jE>BRVO0Kb4-EKks#AORq@rs_u-WvbFLA)OguefGcqx}d=pjBmsA>f;%nHVjXFZaTma"
    b"`ndxPv-}9LKQd^Br+d{jVP>dNSb<9`Lz7j`sy+k{5Y#~X;7T7F6v_hXJ)pb_h#_3aq)*i_D^rQ7At0lH<o<5yuXBuN?6&WaAqTK}"
    b"eLpCEFOjbwyBvI{fKa{N@&)az;lgx=2bm9u9l)LwadJZcI>+4=P!)d=P*sr`H?@WN+|}@%eO5!)<Wle!7;y?zd}o{}g)j2+T@75Y"
    b"R!E@^%If4ZH!*iTM3Mwf@{n*EpcU6#Bv5LDW(zbVAPU2{(Szo`nP+$et#Jre(4YgF6k?8$J2)P4Xe;J8G7jx-W+B=W;dBEcH~6+R"
    b"Q%Kom>TM6Xz(~*~HUh+p2RON(;Pa=Q*ls%+R|um4DnXymJCwE8z6PZ~LG~K3j~AB%c0Iksx)=d|hkM+UI`+C}<lhiLcJsK<CHVpG"
    b"rQojJ_w}2`eVepWN$d()<7)%JEKH)FU|-vl<(42Fxl2vhLf9>u?T+Dl`0geNiUhn6L|TB}0XaNqz}UX+c#i2#gZm9-4+zE$ha@))"
    b"yFz{aq-Ah&DxqX%S2uSA9*o&$66}EBUs;HhB#*xE-Lz7*N41LEZyfc4d*`4Hl?UvG8?Us_4My2ES8y)3x4r_?raExjdqjCHT)Wq1"
    b"v;W#aHo%6pk`HdJBiYS#g><8y5(kF;k0cJn6enBI)B$J!6$xUtE--RJ{ywJao669Xnz9wm!;}S3A}vguHp+p+5>%n5Q4xg&fT}GY"
    b"t@F?u;Bn!gnSxG)g=-l>EoFWeOGEqTf3%WGvYnM=e2=v`4KuaGHg>#6XlH|asU263v@LL7;}_4f)j?J44>m}LlRT+q(-;`L;kxLa"
    b"<RRC%sP7k8f>BEd6iVI#w+ULu%;?vEfdFD*!n8>0rl)gEmkfhygGxbP0k(`*J|v0fPEy1#v@(OPV@XxrR^p#MBW^_9_c4Qca7(AB"
    b"0D~Kd5MlEKsuR|kEi6#EV%-5cS8RH~8)#BE`d58Oe8FS<-T8-);`&y6xVpIhbn|g?H$jx>E*jkm_R<dLqw+D5g=N9@bfR^x2kbKf"
    b"2|vCqGmHZN?O$@^N9}&49?}|Nd*Io4cy$hm%XA2AsDQ*BxBKeYgaUgBTIL?-cl;Qk$DjX>Ac12{K=-P{0!8?cSe99YP>r5>Fhx@K"
    b"c5g~GXu_wRIx7<*h6#kbM7#y2yy|p^_^d_;>b1|-07T(=j$3+kNS7rfpfEzCyIV)sZ0U>w+s^~2H-Avss}Xn3wUeQ$b9}pHZ0~Q}"
    b"YF7EwoMe$(Ia9W>LZfl@Na89eB>_qiahVn-aO?-vVPtkZ!sk-{Tek0QfJETK>;|hB_Qd<kc%cEo9h6bC!p)5>+dfF|WvA`Ovy(bC"
    b"w{9=bk_}dc=WmN*Y}D)Z6#l@1FkJ|;n}C#}G9kEsQNv&2v`fS^9-ixaXr(fHLn}cn4ft?@V#h+nc_c)?wR0H8P^$fwfLEO^7}9PE"
    b"Ira~8`1{?NYkqNvPgf>S))MjgN+!ja->58uqD4<rYkZS(4-;T*en6Z<p+79_U7p~ZH$4z6a`<oe_e=NgbVzpnp!mb$ujE7ZG>5KE"
    b"O$Te(9gul+)HuNrIswQI$&JPk9k~Wa*QMl@pj+ocri?K0Q37d&uxAC6?$_MIf+@Eh`P|0w=P&Td@yMSYj|+8O+Hf7}alj{+?<Z5t"
    b"=bz56KD?Vu@2d9x8SYp!d54!f!FA!4t?~f7`*b<=mGENv`LNDVbib47=bOKtoQ&A*`?t(jzHRRAXEzc<e^8JK>W~f`5n%?5%<3!P"
    b"hPtr&xo04jXHH4HG6`*^bAZGAQR1(}+c)7~dI5<^Hr)WcPA8Ab2GujWlL^NEKTt~p1QY-O00;m803iVH&blGz8UO%%O#lEI0001V"
    b"Wpi|MFK=^mV=*!^FLHHmUt@1`X>BfWd97UQcH2gh{;#L#LCz$gMN%XsOSUG=Sx1%~?aGo@lAW2OXmLQGNx}jFE-t!^R`0SuH_wq5"
    b"+pns-fd(&<eKI_WMKrprtE=nY)pQ)^tV~2+q`|c~JwHDX{qA5Ojz;oM_(>>kqEM#d?BZAy=|mP&nTaw9@o$<)@mXe3>=$V!@?a{%"
    b"GL~7_ah#2fXf{u?LipKa?q|8&7-#8B1Zf=0por2W7rMhiS|)|eO#dLiF<+;CK8>T18X2Kak*0AqZjz<td~|O*f63Ftd{1*VX6_dR"
    b"z>N5aN7E&f)weR4S5PpaysI9{(L757ndeo@ef71Fv-voR^}32^Ce1XnG)apziGmIF4ik70Xz7j8wD16NRCPT&J-uiH7eDj}RxS%e"
    b"rWuGPF~ZM6(>atu8cNRx`EI0ln`WUNn#r-uWD-a(juMSf9{5?|&7!QD>*qIT=WX%J;nDkFFz3gkzaJiZAJOvb(c6n(+9FTO3=lFu"
    b"r_I>-<?!rK44GuE$H;kJtDDI@jc=se>JoZMv2p(C=Z|Nn2Z!h9-n-*B@6R!$rds#l?C{OSp?7lX{d#or_ViZ~jj=b~#0Rm4L*XQa"
    b"BV?RQ(c1uJyR=>1D9N$WZVwn0nM-Ksxx|)mm=nDS{4&Y>LSpGf?6g`notcOGU|zlGc_x{V=!aqRvdG)w1{^z%)ZmSc^8@ea<I|sk"
    b"xHArYe{XL$40d~?-EA3+#=E`ky>b8L?qF|wdnXL`#^b$LySvWD>G|7g)Nb$PtG&HFbl%+wcKR=0ZwI}-oqjkN$w46fomc)~&mX*g"
    b"?QFa|J-Mic^~2EL9_;k@#yhWeU+=yizw%$b9);mxcemf$3CF-=cYALybT-Zo&p#bsc<+u5kKYo3T_+<>@y4<UrcPTp!MyZ>`vCky"
    b"Pl`sFoJ6#f-fafS;TIqh2$zH)l3$d$N4$d<8)EU}5F2@;ay)K~*Ng{x`VivSn@4xpJbF_#Ws{LdQo9oB!u%^x8c^Hx20Nv{q-9Zm"
    b"8?1y1#_@t8i>Y4>=B1w4XKx<F*WMgkorc~#uih3nb1(D@f8p&4z|=GMXLFF1da`UW8E*QkXwYa*(&V2qORLu_z~7>$Cu4t}gA+lG"
    b"*2cz0D96m5tWP~Cff>}V+uG;hGpuxg?S}x#<R${;x=_Zhb8>h}I@|kj{*Uv4M;ZmNXut|#BW=!b_A87sC?zB4{Hj&G!m4Au;vNvb"
    b"GS9X~QL;tNU3n*+s$+$--8;yN-5nlKy{<<9Hz-M-p&R9_U)+`e0BWuJ*RS>)6wLexO5+{goTSA&*pKiq%hJppJ0A&UfcbQAcCou-"
    b"8K)>0vnbD_WTI`?10nk8)T_;8QD%v_B(+0$wb~XUK6oI_qdT{C#RGyg8Ap>cli`XT`FwbGbo}Px^o+%^TD+RdOjAR+B5E-G>$a9f"
    b"71oe!n7a8qjtaY*#WbwaMsYfFNsqRLyqm+)qK~2-F+Ff)9m`f@bPu_9D^}6Qwwq7=J_t#G#6v6-mj<>Tf9p9|BpD!Jw8_v~-Ko3_"
    b"qlwH5wEbmR&1f+fZ`5Z$E~VL_Pl@TK9S&u9!~<hS-1^w06iua<X|(wmTEkW2+AxcG5hXtP6nd!{3}qJPSZ$LoW<;fjTZ*70*@hC6"
    b"_<la6p_gi-$KV}5454vhIjEzE5+RdvCdmM~daBF)PXEecQcY|oahHq}DCN@V%l`gVR~d5G@$(>x$b4B+p?dB2uZW-{XWt=iuC{?1"
    b"``gq+kC#2}^{RT_=I7p$wjusc3Pwb4J9qEzZ(o5!N72M#$a<aBJuhc^#=nZe%iWdoXKkx<l-&4n6bkZ6IvNgkn4L)&OF=tk$(o{a"
    b"*PqX!{1q}gL_*>yw^i{Zty^_v{D27IW@t|ROF+mJ_kmbF_36KR=RCoKHVZZor1>VrRO4y!RhNyRSI9d^_iu^Q{gOsCW}AZAAaEoe"
    b"P%uNYv4(5GgmXB}ehlA@{33T$f|=N2w`=C2jqzmSkEk`B6Mtc9C?UdJZ-7>teevVa?oW^XmqeRt9QOmOx(;ihU!B%d6fxWP27fTN"
    b"$owRS@z<0{$7A>#<ayY0elI%KW2-xg3QrLb`_U179-2r0l%jzv_Y279uXPXiG6?tEV$c>lYz_3xe^ouuU?YG%cU_R;M}Et5w&+O>"
    b"dPWK5;2b!JvRX4i77B7MdUp@jO#63_!Y`;%Z`OYA)t%8&*vl??{~7)bu1Rz7#wwHT=hs9wM$&yHUMNg!@{ozHc8rYluNLDHWM(|q"
    b"2<E0<Tbtpuh0DAle)>rPS1$qnd!Bj8wDoMYN=(RxU=8#NN`<=yuemxZ;HYkUK@1&Ud7I4Il@``*wEvhZm`3yb(mA@Ian4n@dan#>"
    b"p?nR~$d;6%fZpB9*IFa^H_>vJK6eRp7gDU~bArg!5SSsu{1bmsdre^7+2tM};x4UuyBhO70QY;!{L(;rK_~zgKk^G|ppIjkwhxXX"
    b"3k-FUrLnWm0NF{5*!yHH?7hSbv^2d#hkZs+bS{gC_yV0Cdiw(F?C+CgZ10PmM_xPO-+I*h0S_9i>fJ_3nBKY}0>1!G$9)?yd*R1<"
    b"Q-P?q{Y3_;$aWhQQ&9t{Loc6&rHdflX?4N6iJQn<GFd|hHpI^<Xp{b|hOEK|qB1Oyo29px4oM3+-B&HPu4p5<2gvT*C@9Xrl2GXi"
    b"PHV}O@e&wJB{<F%iw@7ET-@H>V9@IYq!z1LHJ3ZEczta2kE+vlP)`90W~Ak2{++APCg)=8mvJ%dk(wVs2sm2CUlm8=iwUHax+~H-"
    b"tyR(Y(vHlolzw_4w)YTJHe5lTxXpvv7gUJ+sGwEsXZAUol`**<@W6wzQ08Kc*k;Q9Vq2&PUO%v<v6w+2(-t$Z4*4@T#<F}T&QIS9"
    b"6^4nC#3oO2u!$(9Qo!>qI&a<{2#};eAHsm(Doz5$@gLY?q5+Y8POyI^=Xszu7|6xvk9)n|pex>d?u#-9Phi3U?L56zu3(q}p{!f!"
    b"Rjo4gP+MnQvS#S-VC(U>Hz2ajSe%C(idA_9h0?{5I6po-AM|z)#049VKIG{$=e2$Y$J|CC82&(stKjfj*<FPTg@TxRL6faOtI=EG"
    b"xIJbZ)f=*_zD|D)P3Frr?rsiFvy~UKp53rQEHyijlY$*ELh0N#{E@O4cU~#^M5kIf6$`QLfg9*kI)U9T>_St^In-3W>(2eayeJcT"
    b"2<ym>9jT$Hxl^Za@=N%%Kse1q_TRfRIjcwMj8QXv^pV%X0a*>Mr4mCm$LofQD*9P*dP}qV3O%y?p<$NvwAwX+AY#sDBGWX_1J5jB"
    b"_`nOPW5Y*im#>+L9LeEDR!Tw@TQsy6ef05=o71vb*)Fqeh+X`ui2^85LLbzc<io{eU9I|x?7r#YlVUc}j=@0Tw7)d(%+Ic6))p`P"
    b"j75aT=}2{1f0LYYf0k60+H#g*(x(!L5N5&sXEb*knK10EKPRiwrW|vwwjDj0u&q^=LlF0Cmx_>F?jz$Se#b|j50yzVGO_GMH0Z5-"
    b"`b^GJ*mv@-?%AN&c&;9(ay?8v60kIm8&QG{u}#ZZ4aVB4NJlO3b{{nKM}#R~Gj0s+K3%bQi`02{_U6Mkk%!f6TTEp%nSvZClzr^q"
    b">nz#V5sJw(&it8ln~HFr$(u;tcIWe%(`sZm+E35>^^|ma|6&4u_;7T(hWRZu{4`A~qR6{o>L(MqVqW?zhMPJzX^{MKfBS0n=*4&x"
    b"BY6NN5Xi;ihn+Qpm$ZxhfukFfkbGs7OlYqNk5_^RMdZ8?ZXNoy#TiU4{7-&jgNRP+kuw%}>>Pajq;L@r{O7T40>_66na9Nt5uQ81"
    b"KRW9-uF^+pCY4H9y&C#7*$hEOzHYneGlCRcui25>5xIndSic1Lt(!v~tuB7Th=PKQ9bWD8RAE~mV%Ou?5t01=tmrUM9T0Zye3LF?"
    b"et8rRW^xFM`T7$O9lX+>-=9}@`5K9PCaI|$GD=?XK?Ha}8AKSTIk^b+RO1M4bG#rMO>4VykDuoP?Z*$RuD3p{F)==Q75!c#!K&<R"
    b"TMue0rf(~&n{$rDwfUusjhI2LwoE2q=3h%M9eu(2b5||8N&)Z$@TT1iS{tD$*6U^?r<@}SmI84O*g^c@UjEk)zh%EASDU|e)7B60"
    b"T{Rdp1)Yb|5hVF?v8&A)dX2uYF>H%3=?Iu(wG-l8lk$cUU?*l+pUHCeda%>e`I&2adFjv>N|SXC9ENK7bksVgcc01k>kkHq>aoY&"
    b"*|l?}ql^ELaxUJVd=ei3=7*f53;r=&sF`2rxLo)_hVf#GPzo3aK73OZTgc=FC_KD)QJ*4Uvf~5q&G9ipf9Jq?tbKpd7tc8OhExql"
    b"pJ=GkrmU$K(z(_UEoZLfc*Y2A2EmLesYb6o##M(DoE+tjt(6MRp3X?09SHCix&u(*{U5(4fBde~V_`|I{2%`ZVjgU63Pct4@lN9y"
    b"hnJ~&#ES0g6=h{o^H4CA!FBD7lYCeRRvx!C{QTnW>8Fde{<o1bFj@Oq2Yh+m+gSHea)XG;r^EXYfilTfk@Kqm_+LXld(HFMPnw|<"
    b"E%EXNu{H5;C(Q0UXkr%cFndxSWKEFqOklB=AjHZ;{NJufK$(<YyOzU_Er+e=Ci>doMXMfmW-LuaMA2H5IhLQ5MhbMMKqvP|Kh@wy"
    b"WfYSmUX$;OV-!q9J^recR42brf}v7nS|wO~$k6OS3!^=gX|g4ukWh^c+YsebK3;61XEO@i5{94zg!selZSkR<CPM2`Gf#_ycS9)^"
    b"x-X1fbxPe^8byw%#kMLVQL82BcGg0?&P9Mrp*<7l8^x~TvghL8XV{0Z)SwsCA>-c7rMz~n?P@LbS>e*&PJzB4RkGS~ShC6-=B;*8"
    b"R2mT7pYWX753$Q_sQ4iKsGgK-Vr=>X8`>YTb2<m4R=&WA_D6Ai)sv48R`>i)P$E~P37mV{*jU2e^Fga76WL0NZt^0EV@?y(**xU}"
    b"iJP9LiAhear%i>Z`f|Ci{&q8RLfjD>B^amv)mjJ^7gQA5<P*utH(50-k+)>d*)~!Vg}>0T)+#Sad~bw{j)aWJKgHN|LX05@cwvCY"
    b"xjspzNm^FPz~egd0lO!H9X)?nd1sW_UmsiW37$S&psWSxV#dQ|vQ^Mp5OmH$P{fZ4%zDh|^NikmU{H@+4-BeSdu=_(3(@cO#MYLY"
    b"YCTfx-Tps~2oP95Zv*lU%*&fBm_|4LL<)GwfBYUQ4kULVj%1RriESDp@_gdpsR;3jn0;kbF@x9F>-Jx^#nWbgjo|2D-BM>43h?3G"
    b"9F9=99ve>m*X}){Kr{2x8@Z%En-d!A1V64NxWKT=!<)~_08XRS)bUSiEYtToV$G{!9-dxDJmp-ShiOHwgPs?4#4}{OT%GZm=G9zK"
    b"@mZh38aUX|I0_UCODdWC<98}#tN2Zo&E!-7Y$|h#*e<TYV}+sW@Zb48<!<JsF1qAn+q%egp|`4MLLbvi`MhYpl?R@BRe$q}bl%Nx"
    b"R7QpJ@Va_vX)L{)$b`}wY1VvNgu$me<nwJ=5IMTx9?cpeg+^QGve8zBh(1hi_O9Wzg{c`e)g?h}h)lIB+F)I7_xF2OLLIYusz#Fz"
    b"jN6XcS~FKy)lgV)RCUm|7QW~#mIX&|@^|7tOZYudC6tewV-pc%M6l#h5EXFz5S;jV9!(NJgMstoTmL>6|K`4Eb*;L)M9L5&#f_gu"
    b"d>Uj3rfX_cj<#A9Wp`kA?PaxV>SS{A1ckI>X%vZB8(LQpQ%zzp^)nAbO%+E@yJCRm@swdtlbc^ro5?*WI3P#8$XwEbP~Wi5eD<sA"
    b"T&QxTZz>enAEg7g&gr)3%zWtiA(a{3KvBN^eC%BueK_<EPERfl|9;`<op^t6U`iVMyCT3w$Qd>Pf6GMIWK%g^xW7+nCiqd+2`ra>"
    b"k!2e6x*FI8d@L&FXVs#PViOs0SwHs^V>r%bM$M@eV^d-ynknEJHiUdRb5u*3%B;)1bUFv@V>@IZAJl>$MF;o|CrP=v+20eLagui8"
    b"B6Y4-BokKYNDe;MK^_Cr&@Taw;<DqnrjKL2xoT`?SKd+GG2z+?0u|0tNo$+8h5l?p2V;qw?+;H7&yEhfvo{}BMM(HyC_>9g30qAA"
    b"`>%Sv&Y;)dV<^=VCfvMP4*@!<gAFNThS5khDeOLkQHF1B&8ed=PRmYItpROEufKxoV+c#U29X!mR<470<iHPhNy8HsR9KItWquPE"
    b"(+{toMe&8p#jjNVX~SUmnHsq|q%tLc0?6`Z02g0PaMWsRL-Z`dq`mC5@+}3UJfJty?7qtdGS2~8eZ2uVZN>AMH!I^p+5bNSt$A5u"
    b"%a04nS7iQ-3))BJ*c-{Ie-owIH_Srdr(x_t3&h?uoJCv3EX+MRfJ#=NYg5S1p?=$h&9T9J-WaUqn}VaEXb8zFr)aSdOeqCjj|ypH"
    b"0G5yar?Rhlim%PFn$+djq*+bhug|pF@BigF(MIy~Dd+oZa(m5C>|2ijlx2d0p3&)|ikaQTBtEJ9wParCT;Hl7k6J-qbwOeM<%HTR"
    b"Qv3;A!!m&7PEzaG$S=f$g1%4)uNrl9z?Yo@iIymBmV!mu>=ruUiL$So+%uJ)baHIR4kK{&l)QDi6h}<qk@BQ!JeO{kkVx?*ye(4;"
    b"lSO%O<MFWW{QlNBVbIqkhSYrN#3@|=ik9=zxpEDb6;09Hjb<>RP*~$s-J_^$n>@-RJzc_lAjQu|C-7rMJxrX)lpS64g^3QRTvG-j"
    b"mV&A&$_!xUP?B9kXRiHe3y*v``#PLkQLI&;#h43#-3v)~&9F6Z4Z&SlnsIbDblA#t9NvpzwI5nXt3)XV*URFnCUYByUbTqgW1ok4"
    b"{I&}=aGC=et~3#niq!axbu3cXH7&t6Yn_bpCUk31V-D4BpSi3&L0l+zTVJ`@ELwanvAb5MsFgog@5ta)fhLEgTx0~fdr(<3x}?cz"
    b"cSA_NwV6X<Nk|<2;a*^ca_)sGA1<OttV=!><5oA<dM&PwS$;R*m!_<_?@_rh&$<N5y5H8LgyCQb;_|&Z?nuSUz2&<g>az%A<&D1;"
    b"*sr-mDAs1S76CkYO|BwIl6vH&P&83hb;5O}HdSv_7csA)(jq#m20gWC=j2qJ|KsGq(cUMsLL7u$eOc(TuN{v3el|+uD#Ovdi`y(w"
    b"Vjrp5K~+*K?K2tCdimzf(oJ8N{?VoQFCyjEMs2=s)4Y%bH7E0Cij8aesF`|dbh}(OlbgFXQ1pD~33fH6Dj7ne&jURggx4)Kr+$wH"
    b"YS&k=U7)V-#f?BahQuB1A*#ey0n16_tA?M3;*~i^KL!CQzQiD?jwq(@qu39wRm95?8&w;rs${C-%IO7F-=>L9EM)LZDEs2`y#oj-"
    b"j58y3*`cH~U4m}yU$uy%=(}<>bW+4qC{^{_%fkHAPoh5{{@UrieyOqzK3{YiR);%usz?l^3VKWxEwyOPLSHTQL62^=U5hneM2kuS"
    b"V2Yt66S@*s4X~64*WqD}dW(6D3rnLe4HEH<OO`c;sLdN)P340sn+}T?Rx6?BG)>icq3B)LyOZ-}z`hWD51NVoXCK$J*Ol%JRq_Sy"
    b"p?Ij)>JTNIeXYzL<3o7))E~UurCSyaC*sn9KW|=M*#lUmLzr2gW1QNV+VD8Esl|G@7EG#Zx*_^$2SI0>j7r<LoUIys!?~!Zv94gE"
    b"!C2YGElX48{uf&zR)n*r!0I&O3yP~<)r_YZBKN33H)FRQW?D381Ma9TMT7cc!MDowY%@<?tw((?8t6wD&y31<UJTFLBuArWMRd{M"
    b"2wD4H3tb!8fA*@21y$cts&2z`^Z*cRZZBzi*$@_#w${m7#?-}d=vIKVMQ{Chx*<;*5CbkR$If>TtRDA!yMKRlw3579t2VFJ!{yRe"
    b"j|Z`2gHt`0bWCJRyiFUre4y4t=r3rVnolIjNsvN^@^V>RRRe~x@Y{T$%5Xg{(akknRj`|{Dr(i$dTSwg<ZDyKy#Zy4cfSQB?>c-q"
    b"1n*Q*MafV8ag$B;(<XltnnCH3ikL@9{x<-d(cz9@4#BhWS<K1uNMe&DWze_ujW%mO{@D(XuT&EGFy}k)rQ}~q$cZS*YN!#)?QD7q"
    b"DmtZ~G;vz?<x^_uhUIJyADs0gRo{k)C5D4l_fU0W!VV(UusVpej+Xvh<XA^Hvuk{J^{o$`MS!BApJuooG9kV(iqf%WhpEy*5ZQ57"
    b"#7=coVG=+~hi7%zW37=-1gN{ZKw||p+5r6vL+$#;>%FP)Tz5oARn^vZKU~9<uwu9dR8|O#pQ*+qpx0~`)@kNPi&rS_D)XtjDq*t+"
    b"7yKy5mx@`hlsFB*GI-^Alqc~#_D4K#=0nYRx`ds7<|k8?;rzY(CY!)7O^T2F25v3FsAx{;3_W;1f#<cXkzGFwJzo!T9kXrV=;D4Z"
    b"haY`a!ynIw&fy(arOvQ!__vBUV@1?trh=g(Pm5(dFGnh`ZjQ`XPG+`p)nupRaTG+*1w2*9FGJ2WU@QLp=-?@!6<4f+dLnNv9%LUq"
    b"o#ZNBqSBKm(d~4q-+N)eT*0s49&nNRs0`t>b;VnCe^G4jsH^eBIDFBoEy^U0W)abeFLymT8#`W<7fd5yHgqdjR2g{sW4w`8eQA<k"
    b"Jqed*ZVSbtL)d!gRB&xcjcPeZ+DK__QC$_Blynyna7sRW6c^V*`2$Z+c$0UOJT@q2)|K)73BKZKEu+6aBQcYOf8%FEhi`$NS6F{O"
    b"H&@p)8LP8BL@mFZQ*w{jaG&5$5e1dS(P--{R2qB!L-<?2(?L&NwfhaDX9C>5@~r9ZtKF4;Awa#M|1CwMW|At2X820X%A9N*{wr?b"
    b"Bhy#{N|W^UuPpQ`N*DZt89bX2+WMEG)XkEv5wN8fwcV)RG?q#%VkO9^4uhIJwe{*(o?^dDf@xiqsIr6S_s{~fL%6uE>fl0?x5W!a"
    b"xZR)*q_3x2l-}mAb=J=WItyUQey#zxy<=$oG~E9OP)h>@6aWAK2mk;8ApkN3rzrRb003nX001Na004Alb98erZ*y~FF)}hQa&>NB"
    b"X<}t~Ut(`>bYF0CZ(?OGaCx0r>vQ5b693L$q0@aBdj}kwJb>)+A)AmH_BJ6Kn3=lE<y^8XgEoGxC6lnJ`QNWwegH{krs}8)*ix(C"
    b"{p(gJrRQ0avqBKP5+sWv$t8=)G!ReZcJUiwX=rw?MK+ty&xuU6DDpzUH({DYvQV0Qm|so_<6J1^P)a);ndDia2`iSsT8U0nWC_Wc"
    b"Ud1vX_2vz{HiVgKo(j=Em1(|dUeqcUPwh(?<VA+kniVaQJd&~KbUsdQCuD4xTfUELzHd8)P+7bdmhGUasqWm)W(y!g>Uv4tdH0?9"
    b"?9=V}#6O>1T}>BrAb9Q&_)v$Q5-NtS8@Z$7P>7S!@ew;5MkmMpzzsro2rJ&PV1ehljCQL-GCz>uM*mN>QFwkZ;%>+WuIHVwL*}`B"
    b"0N+P^<N+5k^cW8hBR*oIx6Yd<WWuAPqdpG?gK#t&4&87l+<p`e#84a`4F+s99F2mZ7aqUKq>zfQdttCdPF{otuoLg(kaOk^N5_Xz"
    b"|775KQ2?w0Z*=0Z!O<bA^R?6Igd&3Au+aEa32l|R(y)-&r$!QoXDzeTk7Bk|;JR&;ob%hs*<#{f&-^db>x<bJA|nX7ld?pR@tDw5"
    b"QzBv|h-+9ySz(f;OT<$yxE7($vm}ukvXAVC$dM3wWz{-VhvN`(b4(ij$bn(j64b2r6yz(xAN;J;d8w^Cx|EuB3GJQ3H!!g(o;EBM"
    b"V%;+-jr$)bXBYIo+j9QlM~f#tUKFM1w(c_C8t*&Lc0j1iExY9$$|%~`7^>sDisA{g)l0J;i0y3`{w$@?t^Q`|$5t2*jV~EQ=?BWU"
    b"j3CIhum3iF6-fv&Y6O+3%Od4jC{Fh@D42wN_{`!`Oo}1{)99zPVN$`9%F2QZu$yUtSoB<3|CLrMV8-vK!G1+{nuq|AWr&diw^xsj"
    b"<}pRsfP6=iIuvS?0v0NXd~w-Pc`UU>S=g2ZQ8Mw@qL6X61mAl0oqJ!MHQM6ILO793Ll(zYLI1mR*8GzH%-@swzvhd{mH&BiJN<3;"
    b"f!v%eJ`xKyY>acGL>D<-RhogXW06|55S#pi9J%P@df~3;-D4Cg`w+vIg^8J?)^zLmS5ANB^WV`=TQ?YmLG#+>e<#0}tk9(*HQ*{J"
    b"J^sL!@W4u)B_NZ7-5ZB|Mi(&+DyBk&iiCp4tkOx<yaEA0Ah2D;A_0Upn<UA?61)XX2}0h$|4Jmzu9qDJ%hrR~jANDrAtMMirzFj^"
    b"d2&P=sz(Veg8KQx5}jZ-7A&CIg(4`IBw-4=9B2+otVA3F`Y^8LS|AMR6_^jj7zl@aQdReqA#|XMivoRRDq<wfW5%(y8k#kT2BR;|"
    b"FQ=C?(_PW8?-a=%Q?e8(xP=qWpxnsq*_HDmb?&gpO^d@^1#!Mn6%r@Pj1`y&Evyzg_906Pc7Xf-x{o9;>)hZjvaL%1Pum894Ij|I"
    b"7GI@tRj;PFy3J1A9e6cJw2h&Q(?RkGOI-rhP-FDoNmC7P^ptJGuEG+Cl&_E&X9C1NA0gdBwM{1nZ|E$G)j=w<OeyZ0PUo9rPQH0;"
    b"!prj#xR~WT8fPFGsl9&RhaGxvH44|%h<SMi<pPI*zz8lOu(1Vw-gjNMODy*Ze&N+S>Dp~AZcpA(#HUixs{Vd~PWaE8+4Oqxs_br&"
    b"bJC*S%|@>v-9@^DJc0mac@9Nb*92yg8M?NDPRa9*)OSIg@dtog@TSVrclQk{7A*0V{7Y=zaQOx8hh+2T(|=EB73Q|;fo!9Nve5jX"
    b"gucU)yVHiry-nV~*ndbNk#{K!JFK;KNOKkf%a#?J3t51atk_sEQAYA<OzZgd5T|;eR}WH}L9r*f$ss4p0p;iuz@WgUA=BlUmOAPU"
    b"D>~@lTem6>cw*AVOoPB<+nb<ODcosjAc4%16UdbAQ#p?X3>p5unP$h{n<=oCp+bK$qiWq5V8{{aS{4AbOGs~O0R3z+yT!J<ZXgh{"
    b"({y3Zt8OfwMD-AqG7jmRt(m@ul7q~6|6y_sOwTcZ-=OUMf!z9r<rkO+BBohf34pBXRe*}`FPp=+`1P(rS=1B9jsvsc4{8jVQb>y("
    b"NZA4r?7zkGry33_mMy-aIzg6czrtCb=hVL6hIfA$szcDNCzWc-QaXf`7{i}=7DX}MIW}Kh%swr;1j`P|yrFCF6lLOvWs>hFNdU|H"
    b"Ir4HQd+n5i&#xS7*W;SWqUyPkXMcMX`~NLF+%XJ#SP3`0acf~U=2ZE;H@(%AJJZ|#jD`ao<Z!ygyqBhDNI*o^C4r5NL!@OQz+z$j"
    b"1=DQBZ9CK3rdcs$AKdTpePi}(@1qB#2F70?;YlJ@f}RHO!||t8$o^Wv($Dn;74EgrUKDw5Deg{(Ehge8heeIBdp4iHaSd+7f*@5U"
    b"-$uKyV7Jt86yCy0N23TaYW_@Kw%>?8BQF><a`m+_O{S0#B{#DW(b?`L+hCDHyJqsj=-beI!HvF;-P-p}-}n85$<+7j7Gv%!cq3}A"
    b"<IY*JEODZ`F*{Z$AYo;W^2WX&W*n}}J0~3+QCWS&qD_wmCG;j2;~R5Rg8?ZYQ}Zu^wdeHv&2)~am<qKW+RLDx;OKW`G=2C@8BK7E"
    b"oE|H|&(muhc7L6oe~)Q3k-y@1EgrG87?0M+;S7!@H5c=Pe46rT1|3{-w$qMz-Htrw73ZGL{{T=+0|XQR000O8001EXq)7%<Rs{e6"
    b"ZVLba8vp<RbY*jNb1!dmb7L_wGB0yuVRCd|ZE134E^v8$R&8(FI1K)tUqNWNgWWn_n!cb{GzWBDw-y+B#ZvS(Y=xlMN}|oS3`u!g"
    b"umAl>*^cAldIl0pBK44__>f|ZU9C%P9JslJR61#LRVeFJ0-ry=8$+TqZD1mdg@u(VOg3KgukrX24&vbuE*=hGB8y}mGsb#7m3uT{"
    b"W+m>C%{;NoW;hpio~cPQ{b6;{n;M-%DI5u)7Tn>q*ZceC{rz<W*H<?mukRzcyZLhUiQkQ31c#?b5e!f8@8IN^9}oWMU0mMZJY4ZF"
    b"5!9ov+ffZu&nh&;I6grLL^vD{a4<aTU5^{phcW+jb9+UWhNlsn_TF85rb#eZfACKP)o3uF(O}T5(WqLZccV8LG<wb2z&~NH*GuIT"
    b"tX`Nzaw9ArL9n!3Pp4M8@T>>;s3{cM!2r%ju$93%cwZ|OdW=w3!h^^b^2!)(0`@S5S~*`>2UF!>rQBQ<pbH6^DkKa2b}RBSlNLX4"
    b"vT;%vBQ`-L5s6bvNdm^=A6gZGnN4D+IVsxUFakDFGZw-g1iR6Ow{IbnML=;2LzrS3;YL8ye#K*x1GPy+LWJfBL)dQ&@9&6%3c0`4"
    b"YlmJER<M&y6hAw-mDCH#kqx<FL@|>=l?!1TM4#~#2=5$5zDXtu{sx1-o$tTMCz)aNz3nX+8C$o;DmPkN^vucD8vYzXlYAZVlElHL"
    b"`35w)#*c0j1b%CxvRAVtB&==v*84h`Z{SiR$*gh`?50RSS+Ek%+#$o$g;B)}meODm5Sdqq;T}ovRvJ_)MfL*BO60oVs~4_ZIE(a`"
    b"V5Acm!4#Z^)X+&%;XtddfARhja-GU7?jY4U7|XSjMH*BG@$GPLeTKjN!^iMHwMAKyc0h3?c7*T`(B%9a4*YoO$HO`|(5;0j>eQ$)"
    b"!l+KRnvBwyM4l@ngB1S~r_CmUm#o~1;`}F$1B`+!oE_bpg^Umc%P7}BM;`>{MTcckORCp+@6}u5@D>=k!-;!knX@on89ct4gl)dD"
    b"yOZz5(=I2T;i;3R&)<vT@$vV9#aOlR5P}`9?R7KS!&a_P)p*4p8)J1xhcuo;z*a1RLavBBBZgyd1QTk+giVyfIw5SGCoK>Bw-^iu"
    b"B2^z|f=VayG_2Z^K+7YBo`)|s)?4%{2$)m3<fTQ+%<#o2y=V1%Qoj>QX^t?j;@BWiRKJceB2CMQn$!EH9(Tt32c6llGdp~Q-!Th2"
    b"dE0rYKB%@nV2hxV*{0=D_*y2!)Ht_k;E*!`t;FdfFKzI&HOW-U&VUtCYipA}omZdQd4G98vCu}%R6!aT6eK8eo|Y>Qcqxt2DTVW_"
    b"jYA7<WGRK~Xmv|bCw$ClCo*1t9PQ%10o9v!aA~<xm>Q9jM$`Y<mLa@UYb>}Z+b)q<Sv5h&S1NULly%yFYoJk^OEsIjR&Q&j;v=_n"
    b"F+4s&d3|Y#tA*_W#dEn%)l6C!ggfxQa&c`^gusB~{%=$E=4nZd`D}3V<(c_|_w%M9KJM(d337?f<W`$pWa<}IQM`?TC{oDu4DV)_"
    b"<FB`u9z*~ZX*H?pFI7%cVA1w>w<Q*9T~`=Z!9Pc6FU2Y~8WQb^OuH0axM}~C(VYbQ9_IxHpK~g!jPo3;Ip?e*t-st6VVjFyd|_sb"
    b"9D(n=BuJ%Aj4GYd#fbA%C!B{nJ7bZiT+~|vw#{zz#%)SDqRU?dbD5PRb}LtP!DuTk`ya4=e`)(wMl^7$z~o5gS|!qsc3W|TciyR3"
    b"WNvg2L5>}3DX_%&oE_IT5SUtUZOXsMn60lzyS;*z<DG`#=Q}n1Ur<W}1QY-O00;m803iV8yNxGr1^@t*6#xJu0001VWpi|MFK=^m"
    b"V=*!^FLY&dbYEj{ZE#_7WnW@%VRB?HaCx;@OLN;c5WeeIU~r-mniUmGlgW%vZhG#dX)m@00}+sfn6Ch!B~8Zvy}JNkq8^r$R<<4l"
    b"u#0bZKkhC_DgA4o+l{m;AuF}Bm6nFA3Qb^)B)r4{k`!6VHMfNhiIMK7Br9EHWLa=6h<sK;=823brK6F`%0gR`nCIr_hMP^Qmd)ii"
    b"Q{*EjUUG{Qq@MT_F8zd+S-DcFY-YYn{N{T9yV5cNAp1sHl`Ctdu_G_&p-Sd~HBkIu*v^`Lwk%SXs=PO7pUZkg$fOXG@x-cU$+m?S"
    b"qtQsn6)CIKNT!Re35;6jJPk=HwJJnNwo2FyDywoE5-&RbG$QaqcdA^-9efha^R*1zvU(a{#&W=US1)^4Yi+0ZN~VGYZWV-}-n!o8"
    b"<SO#MLDZ~{$xSQat=Vd2C98uRU@Ss{w$-?{%5GeQqN0>}K({m`x!j_Q?kF7-ZUDBHJnPJG8a3Df!H@h!;Ma@?YwFoz8wAv<OtR8|"
    b"dg{UAuT(zEl#b8JK?ESQQUne$nv|s67;^8;xpzTTz_hPG4ihvqiSY8Cn<h5s2P5s@Wng5w>P18}L<4J%*%x%UP%h#^+^3S~RT;E`"
    b"QQ}7iOLb9Tq><~rwK>n^V4<h*T~F#aLfv2l?xpQw;BQvsu<+qskDnCjyg{eNlgT6`AK@Lx@G%*Ot!Vc;5`9L|>BPy#GyI&P?4rY{"
    b"G7Ple{QY2a%n@lSQ;)!j&*42i58wohR>=XDd5h((YJ_aCe3&(0;=V<#*PY~f>ue^>TP-{9Y*hAU3oolXZRt;F)9a;SiP`7LwM2Ri"
    b"9#Bhg%aioUX>^9(o(e=JEytA*h9A@vl};r6MCb;>vxRhxIigIKOhfT8s>pFJjy~dW2FV*Q`EyJ!K%_kRUV*FyX{H29n5Guq)V1&i"
    b"a`#PF{%%aNkr}_JRppTJs!Zk<HDb<blp(g2(iy^MNm((o;nUgNL8XxN=eL*iLY7qdn%N?iP(u>Pm}Lf{;5sVBTCxhpwB;(ddrYP{"
    b"b3t3<Mz)2LQ*6D&gAXmd7U*5IgPTUn5*%W^hvUocbmh_|Zqz1JVk0cdPjYX9%TyUKtxH~AF6!NN?L9L_7QXaTQk8PV>PS;UJpdeE"
    b"btQ+aa9>QQwXz)gfFgNn7M{V`1@1U#z#Ge#>3LtC)2Zxy9)AEAua$wK#t>o(vOiAx{^hJ5TYweD2|^9Dtap<!-${5(c)R%(MP<v%"
    b"vU0d$_VRLAaNG9apb8=3jH^P}U-XLm;j*NF$q3s$I`)N|S-G<Tjzpr$N^GN=kYNo+6<Coo{#3VcPGLw~z&+6Mr%MQ(P<WKe-;)$v"
    b"92_Oe#D)GqKcvehBaO$WQ_=&i_iV_p0KU~tZsdo0Xd>u;1Y7PQ6$ImPw2?dD9i)YzXE3G-4~8Xe=faS{jOT)7%4FOon_-jUQFYFm"
    b"4cii9ASWQNgSyM@0@Qa>cxd1Fp~*IGSGpMbq1$oZO~J{bO0BP&*Kc(S@E^ct8F+oKK=A^fzgIkM1wgk}iJ^;!UXXh<hjF;iET;<$"
    b"@*oIWeuI{bZFK>AcG-F(lP6PUE*fo>V1<SZlD{=79gR*^1LP82`qa`f9eeSf!C$yC(tMF?xeNZ`X(c~vji)neppUH2FM>4cX%8H}"
    b"ejz|tVCMtuuirX!^0VePars{?teXypu#Gu=JIJQiHs|SI1A9o<y4}NgYe!B2c~0fXU^uqA5noFj<IPE`_V1zNqi-<TK^b$E_Kjjw"
    b"CpMk+_<yy}ye5JV7K)+2PHnb?TI>HN{fxAd8XrsyPf_i};Yq3+?iDM#3-=*(C!v^xA`Zp$F`tBS2xf(|cnaThd_O{o>rQ0#bCbcY"
    b"h|~<uZhqy_eusPEKJjGw;b@~FVf|x`*NaoL?fJ^ox#TdZ_aB`Et-r#?kZZELXH1)|g<3f+p0Ng#^6`}8Fw6m;f*7fIbRR&=13`jB"
    b"&GY;$-Tx~>=x`k_F*eA8NjQ1T<FLNCh6n)m8X9!F+}<MN&h2vG@~A4|O9tqWLn7S0l?1OG?;4kPCz8}G?`|(}r+LEmOT=l&0hO*y"
    b"rNLI#K$hrW)Mfou1sUHliRs2!0oYOSAqINE|Ma>>gXbqy%pyFz<43%}2UBWA7{doVjFCI2B@B8Ql`}>?G22H|I10Dkzfem91QY-O"
    b"00;m803iV6Kze;h2LJ$P761Sw0001VWpi|MFK=^mV=*!^FLY&dbYF9HZ)0m;W@&P5cVTj6E^v9RSX*!7x)FZ&uORp&0bU(TxtyE@"
    b"Tr?M_P1}<!>}>lGxP&axHXBLQA*nd-ukQ>g*|HK}7F`4Dti+k&%<!9UhNhH``9g86g)B(Ch()0dF-uO&N)kDri$ug3d74aa$!!*c"
    b"SVF=eioV2EO5l+j9Z*VpJ&~7E86tIWu4GQi*eo+KBlYWV@Ysl`swmgZgEp#4jMFjelIuoe0)I3980TD<al#w<su0F-ZJOu*!X~}m"
    b"&FJy=uVm;<2k^~se-Dg%xU<LDTx6UvKY&PO_QpLwC}YJ7qhF#a`Grs;Wu|{AxRhEaObMO5u^BItWl*kH)c1SWlga3L0((du@ZwD<"
    b"Sp*AiJo-3#!tAgxikKB*cMoIg_ii2@L7G~7O~!(mC}{6*54Rsz{v#5|VlTlQlV_20byMkQh*Wz`%mF^$#+v(IdjviypA&q~;<q@H"
    b"1v99{R#K%bE>gCPv$=an5;$K^^K4#g;%8QA@WN*9g+75V5CCjRr{0XxJ~@m0wrH?Y!f<c!9t{SAt3EmJlfnDl==v^<&d&EsUiV3a"
    b"lJ|qb-F~Ux`XofDi_5JHdK)0Xlo|a|#hHgnipOco2j3~R9XO_j4x!q9XU^;32A!~yOeU{vQ9;7JaIbn;=jLROP$8-V2`{#4D`A#x"
    b"-Ek~5*Is>IV+81ZTxEt%TW8uhv^5|7ispa1RhxZ)>z_B+)UTraUStR~S1Nr%C)|)v%YztcIcCEzSQrFAORx@VUV$2N)i5!T`Fo-A"
    b"6_o7pk^tTBWf$!>X53_Gxv2Khhth{S-IYQQK1e~$_BK0Y5)y&3eamyLZ4@_^Dw?W7IVN3cv81e^wotxLT&3zH&iD`uZMU373dAH}"
    b"k<H`8NVR5j$ivbWHJm{PUl1chrbhAv;_gPv-;Dy*ZGD4m$rICdhKW30a5~*6xlJHPeIkmvWG-8^DX&SOMFE?w!BfxoJIau{TG=IW"
    b"M;Tu2QT|XOEmt;%4~RGJzR<WVnO?@x#U-6?J=uMKvLWjy+WGbT?6OtSkUWUZDsPa0sX1U6RBT(S;9xTk$PVgg5DhMX#|C}hf1%pM"
    b"rm~ySoAK!S@86yt9-rwEi`wu~A10ed%(E2Zw)}0-MO-dZF&8{_m|(~f40?)4S)vlnlDH_OVf>vZ6%btqY*q&ng6WEtir2@mVijJ#"
    b"gj4eGAqls>TQoyo2AUOxkskfi12iHl4I~DA1e<*T9-T#=vvCndU#D##9W-%)P2+=&uhHf75EehFAcP3iveox-$-oFD%-SB`Hy{mq"
    b"jB#P+;_r>=hT29-No8%6)hq)7z|yWcl4lvG9Zo)8+qH|G)2@owLaqvy=R#UivHfdv%oYr52K>CsKizXbUIuQ&KnTMBek3F9Mg-|V"
    b"7=4jNw(e%2-F!FY)ak!JzMYMh+)l=awu=T~c-xE$_&K|~`hPaXL6D5EfB$UHy79s$;W>QS-n$pCZH0D9=G-L9;j^l^qk<5fzP#^("
    b"V<shj0RbekFmN5<N?VW=@tau0hPxJ&^P&QYJcp$Zqa`*uJoybI`kT(`w^}6*@F@1O#gJ{M$dq2lz&-ruletvZB=EU2-RfDe1l<sl"
    b"h>Nw!-2}E0gu#1G{Dsczs$(I8qQS6v+HMXV-TOGxpDKqZC_m^&S!}guI7)Kc%(W~I=(!VZ)ZCa)r!ZI~sr>_|V|#{2-3@KN3heES"
    b"5MVtD5Iz4A4Wdgz@>u<$=^>h{bN4a;yV$fj+HGEj+m|PrP<$bv?<n0h(^~kEj#@X+7A$r!@XFVH0$D*6cpl9${C~n6CGmwUO+bCj"
    b"(jCwqE=|@&(!Acu{m#dOt1*sqsBv9D?iWO(;y=FKJ98tL;7Z;x=pTk(&4xjVcWyvH4$$$yeSa4OjTp><uioxbjrZXuCs&<>{3P)0"
    b"REw>5=mz4ApQ^GCu7D31Nn!v5vZM!#{$YbnE|#%&_b+I5sdsw94&|w%X4gKw)a<+VKaVEQ>@VLR5D_~Uo@T+~^ZAvyDZ%#idOX;0"
    b"?xGT`lq<LrxXB*i;5Zi&4uw?*oeEuM^>oz&8BD6%IsXQKvH)kMtrQrw-i0J+1XY;=mwSg3kAlozVj8})KdEf0vvUL}ZscN-aTm=A"
    b")^S#Gs5-)dwQx`-+d1~?DCQfjUFJAe12$}zAlv8m$FcPdP|V^WvCuGZ?V&zkTnRgO(;aT6Cs;!Sc%5Isyp>47{1Ddr$ai|34}s`>"
    b"++YTQywZ<R94Lyz$-4R}nX=1@7bzh74cYjB4~5qu?7mgEypuu4uvItM&lG6jX>v#IzLWch@$dh-9*=4hcIN=5w%i^MzS4=}ynunX"
    b"#BziLx+DAOy{ku8e~_C~knjU2-BtQ{o9l?X5#&(WoL+%jTUL;#t$r$?*JYn@MhaO_a*Z_E6LZ2~B+NNuWH=<0u^eVa#;8-<FettS"
    b"h5rFiO9KQH000080000X0A&VbH_8M6074D`0672v0CZ(@baO9uX=G(@UukZ1WoL3>bY)~;a&&AjVQh4Bd2VBJVQpV*X>Mg=b!J~;"
    b"WoTh`X>W2ab9SXy{cqwn82+8V!m#NI8nlG=PFve(<0!4FaTEcaR-LNIAr7@_oYZlOIQ5U;Yv=m|4rx)VIQHYm@3&vh&d_3Z^KWlL"
    b"SA++ockd7`sY{8tM0c}E@BFmi^F)tfNkrr93@yitW$$4+dFmpYyx@203C!3Itvnt`fhi{r8tqoh<G}R~!b}D`z7lwYHl9P+spfd0"
    b"0fN8j!xG(dN!Uq%-U)X+fdaY-;VkNL#HcN>*mV)+jzV)!B8R+#oPb*Mp69xnZ4vsuCuD%+3#>?Q^$J@#L3Zf6MCjdW#W)=dQ1F5s"
    b"Z`<48;8id9m=P%n!b0F(py}oWJ7-%#VRq#)Mgx!~=&F_3WP(6N9sq3@ZHUBy#5QGA?ljr$>~4sJ7fQ<4z(};jZy{#NoQ@`c3`nZ6"
    b"C+M1T%#@9Yz}CjC(H^;A6j#IEfymK|r;P>}Gh`%h-e1}c1dos5gGi;g;|LN27G5!7*=B3{FdetLdq9G$6=pPf82xQjP~gtht3^1r"
    b"8L=q$Lup|}IR7@B90RtG1B2-fqbZn<JH)Y~IIvv2p=<|YM*)W*;HoMze`Cp=Ps~<ktqO>To2@4tu$Fnz|Km$Ho3Nva65jK{Wy%+p"
    b"3Tv}<^EjMXvxoVz!VF4**YIICB%s4?5DsLS6do(!`W2k-ZHcf#-wHY9R8k0>AH*?Rx5LSzdiIt&64C-RHwNAG%T`}?NWcv)VjQ4g"
    b"T#K@Il7L$kYomjr*wn!Q>yR4X(^GrKW&b$~*6v=UT}0Xyq>iP2H+mcO%Y-KY!i{t^NJr;;&QIiwT)7Wq=Rj5Ywt{fj8@;Q`DnLLu"
    b"^{NUVYYhd5F~w2%u5zW;@20~lNH~!^`W-JvDOjiZTcUOhfe<XI{Z>mdP)lUB0#RicG&)xrlG`2g>umepzsxeRXFQj|#W1jJl?Yd{"
    b"UXrX;iHJVIo0#dCM3ejJ`0L{>GL!g4rilg@=+mbx^wpFxP*d6QYEGp-%xcQor;xa6N0PgWtFCNnOkCa$GS`*S(&qZ=nFm#ju^3sy"
    b"`F!}4SR+yX_p0uL&xcjtuin?E*>JJgX9Bx~IrfBten)L@w{sph3?<KAe|6Bu#{nvor#c_hQ$0@S<GcICay%d3{6sWVF6ISUAW7n&"
    b"*3}z2E$9?dHtM2wvz>(X$4BZ^r9)DFQ8SD8l4fZpr5GIrus6H()KV@SN({x@ubIF8%FsfC(M+$loTN#qYMMrQbNxluOm4DH$uR2q"
    b")diohw$W`p@*wIAp(7nmmW!w9Xg>U=8daCB!$|&CT#nQOokco^uB%PW{uRB>jBrIw`kT>-3l)7fPx{&BtQ?uSS*VC9O3~{94pjT9"
    b">Zw{os<8wi5wwobd8$S?<Y53ZQ=aQ+w*vcMbZAj?6lqm8&rh6)YCIa{_NOhTYKWm9K7EfxU|VQ+(O+%f1LQinI?MJ{fu?UI<*nik"
    b"r2VJwF*RzYPV5}v4BcG!0_u>GUsN{aJ)+KUrxgp%Nv`mYF5db&Egl&8CT%93ug&PfF1w&se`BBiMn!-77(JCg|Bsr6Rx`St>q0$?"
    b"xob1+imnO}2*7JIGRn`&)t^~sg)Vd4&(#c3Z}^XXgEamFP)h>@6aWAK2mk;8Apj}!nEXEq005*H001fg004Alb98erc4=f~Z(nI{"
    b"bY*99VRU6=UvhM8FLHHmUvqSCV{0)oGA?j=omg#iqc{@&?q8wfu4?d(Ljb=)w)l`qJTs}yOy=Uu++D?4m5_wZ1Op2qi7%D^ek}<w"
    b"PMqBB`2z-_Zgsbw?tX+}7?)Lw#EPRhWjyC_NyPz8GJ1>dV#YHhcqtHBk~oEbIgvjQD$vDzeuC~C%XQJ^)wyLDMz0sI^Q?f$#WE*F"
    b"$(!dDDOX7xHji1^i;8TGaw6m~s)xV9V>6{_WkHfZv=3F77a8Sc*^CIj&Z9Wtz24{9<qQQ%i;1xu!?<r1yv&k2ZuTv(2t4aav+>Er"
    b"moH~mFx%jsZAZ30W}Hv_@rVq)Xfk#~J7l&8BhHwU(6Mb|^yXI=C%@qj=NBL5Ao$or@H50+KDBKZgFmT&*jabR5i)Fd;!r+~d^emB"
    b"Hgq|6CsR9`L?LxY6VHhvK5=YkWDK;Hl9H5W=^ZZwFSLs3kWa?Wc;c~e$lWOgGwIahpmM?@pYxDKgiMChMupm{B~P`qKe8tihYwws"
    b"htAlELN=i;waM7GLqaK?aN^po<22Gqobs@Wu*mY-1L{VR=eT2MI30~xWRJ%#4P9^OaO(ThQ5c3k<5T`jffgS7p3NDfB&5{!Bb$%t"
    b"$OBtw1WK4av<Z#K$n#s_e2v#tB5;{#1r8n3aWrJiwf!lbxDj=1kMhaL3rDUq<zeUzeP`&sP~bg`v9EP-5_$fFjhW}OXkvrG9%1%~"
    b"*uEVxxcY25wyDzwFd+g<r1JvDDNQQIORWgPHUb<tBcIrz>k!u?4w+1e&xf`P(G5M1PeT%dqNm=s&&Ttb#E0n&(AXXzzz$q|e}G(h"
    b"H&hqj@ArB=#v=q<9!D`}xDbh1<)tV%S@(~WNiYP8nn84k3>Y!gt0*f_O4fV;xtMb*ID_m(9fVpjBt~i0n&giWL8M($>!A{s$w3$n"
    b"H{iC}ZzqOH7UGz}+&XQoazz|7GUN;NnDEq;y82HG+psv`mO*x*_iBN@wc-yfUP2r@8sn%{`j?=!cx#$+mc%7TKS)yXSy5yKtoJC5"
    b"d^*~?*r_<5Vu7?h&D*B|T4n-0)+;?3di{cnsz_xl>xdIZa)Iv)lIOf=0wnl@kik(k1OlD%EGtVYcLl4=!T|7FtGqMnph*E!IUlFX"
    b"z^FuY;MFVA6-glgZH-XqIy^+*&c1$~owiOmE;2{1AKKBhFJbm_2DoX~<*8qzROzx-<tC;0K4wtqI`{nnveXk)=NL*}=N?wriT3}c"
    b"W3Wh#T`kRxl~ijYfq*3l%%S^^*-}$GOc;Y$cSj0nGv=;a4|!JN%q$<|#7+IMkq=PBr5%t6SqNYoyzu6K7k%A_2TVnQ%hj5cx60Pd"
    b"^8tOUeRQ;sZ-hiNF?8OAIvN76WwL0=+V!V4pP>b;vSI*;%@acT8k&_%>KaZj6B@EgqR^sQl?qc!_ho`P|24CY*I~S@vZ}0s7(?$`"
    b"7DU8ZTAOi%9`#L=N1ZHDtJYSUd#v6`JUO|}yfiD;B#Hmcv8;MfZ?giYTwum&LiFmTS!Pv1dF|$3(T`>(8e8_z1+70J+e=iXIia^u"
    b"6Yk@JqmBkd$}(Q2(vH$X=h;0kYE_cCi2Dq|lCq=#FiN>15*aFaF2!Xz{iBNSNFrko4Ozsgijvk@T1r!Qu>cju@20Y0aXmb;7dOb9"
    b"pX2NElN&t0y6i8m7wo+p?#t@(Zt-~i`y#!0zj*5Z`ZuGkJOiZmP-^2AP#h?*+chAx#=`k^k!mB*!i9N@;jhL3=~xX=l#pc^fb5s="
    b"=T~RvXJ2P}3jiTnF@VC|g5m`rj9F7*6|+k=Do&-46i`wV+1zC~N<n}clA<7+ZWK!6wH=2bOV*{zXq@JiC}sNrkFreETMX`&A{LcW"
    b"v|BS@vLe$^p$?-M2p2R583d!?%kD_OQ&RS_vs%fudt~3B^AkKj{_^d7Hg9#ke9?cNs=D=>S;7VYr~AIl(;Y`%W~<(-y$$${UZRov"
    b"_lguk!jMv)1NccQDRUB2Xo89kv#KBox+6tQ!h~Dftm!BzB(wqa2!sIgVUsnm>!bwh>B>S^kRl|xC!10>S9%NM0`?lp1Hi)SRvzt6"
    b"U3(x7f4cDOv0Fw__k3fAJIEmv1bYCnvs@eDKT~H~4W`6oyD#?zY@ptl+S8`qwR;Y=V(*sKS#S*<$J9z27oLLz@dV-naOgMd?)amB"
    b"4cwmbyH+WL{T1qZQzv1;X;uKitWuL^>orNifh1cFkcihjtC~c-kHt!kTN#`IAxDgt4l2iGF$fIkdwqo)#Z5afSI;_rraHP=KeM=9"
    b"S@J|B`&=MOs&dt#jCB;Z=RIr3{!%coJkY}GkrzeKnLWQcz4(6B`WQ66T3WHBAWe8cZ^N-wU@(h|9R|Laqi+wE+UOQ)AfWv&AwwZI"
    b"O5n(MF%%$c$%SeBm|dQoA75Qu%5u{R8U40mr+}Dt{H>zhYC?5bPz;b-=VDWbxAw(a-@?_@$KNuzDk^nsh)aR9+u$Ps5bF7P0f`QJ"
    b"Yj?pw$@M#+1I!z`D`<8qsWwz20W&+NYT1uqGu1-<Ewq}0x^>0n$(<CNQz%CioZOhuC!+WvXlVC=TEubP0}ZkWl8$#{A+xGJ>Fak}"
    b";MBxk_EMeDZ*ckNLfy1~c1(CJ+iR56-3?ZKv*ooS&5i}=`j>XIA-V?#lp5-vKX82$R&m1A?N51i)$Kph>>vUfnsf+s=Lcd5u*Qlk"
    b"l@bRI5eKd<&$`HX-#&qx@9$n!AhP@b=xUWH75jszZ29zkKEsl9eE9w`aP-i8_U-uc_-ckv&H+91z<G6<FMv%+WuRI%8<vGX4GFb_"
    b"GXu(ndIL4`6$K|B&yPRN)vBk!ygvWy!{ym2P%r%D_@9C6p@Y+}vkQez1!Mr#epBQ!^=`x3zihYf)!Fi_SbtQKR_myM++q7QLbClt"
    b"9U9+MBBe<p<T(W>3~s)~gnUKr;;hgLc4o_B-_BzdNz~^$i{`n}zv<M_60A_Ha&HHa#X)LQ2(w@SqUet7o!+Z;>^53mCn96Z&6Nfe"
    b"5lC-_%ttK*92bZ+M~~a3-nC1;doo_uiLK%K%&ydQIt7s=C_qx69fdrhl~D9yoAQ95!ym6eww08fHD8fZwO0MzX4g+J6LfB^j|?>("
    b"KdQeYd&r(t)SlV?GU$p6Yz>9Yi~#vc%R!aKP?WXGC!O&uCd)Jfo<NP8x>fu3ZiL!c)Hkx0G%E+l-n(6DiJ)UV+V;Yr*)z3U`}U^Z"
    b"6I+o#y{MuuF0@e?!dS8qj1^DAcunFI<C>tUPr<SxH=l*A<6>FK6WTZR22MLAE#h2~q5xx-QH=W?NsBOsNiAX;O$P=e#U|&0Yy$(d"
    b";z=GDCo4{Gq0gf%LTgg|QF`M;2?E`)j5oB_+q_TdSALIJ)2kG0Ad7Oqx(d675QsO&Ake8AfnG)Z$#t4fY`T%pH$d0cvj<=Z5+U-v"
    b"wPhjdv7sXU-hTj4O9KQH000080000X0B2nMh}Z!D0Ehzs03iSX0CZ(@baO9uX=G(@UvhM8FKlpaUu|`4bYE?6WMynFb9Q}_VQbqk"
    b"5Qe||SG@K1A=&IECR<6<d5o<i1d=Y01_q-P*}f#AvLqxK6X=hh9J?gTx*3GIJKcM)9&RweYI*xJp7WffrFd45bbQ0fOfX%}<I&|X"
    b"RwfqAkqHI^+>>>&l41{AWtJQ&O9iq$+>YRC1#MJO<&G<fAFI_jl$CH?3onS;Fs;eh%SLD>9SN+b@h}-)jWEE~c=X|V7{Rej5XKWo"
    b"W{j%6dM9aN$T2RlSbg;xrBC{cLYI%t47}+D(9E!sywyXx=7rm_bQ~R{Ed6*A>GV1}Z_-?o;F8khuaY5c$a+4kd0rZ>?^d(v-S^wD"
    b"m2`VeX*gdl9vAEReV5#E>C!L^`aLdn<&X=NKSgMRUq_d5G8sOgV2&|A_q?1P%h^ja%Y})&-V@0P_7K>r^v$YrP2JG;L_xO--oIzn"
    b"zX?!tL#GDbpAYM(BW+#bT|54!amO8J0vT<&3;@1C?-U&_QY3hOeg#@nI&$-Oe0%d9ed04-HPy%4jh`=iNfcJnR$43L{Bn5S@T))~"
    b"Y+gmO2*5<m_7-1yTKVPNQVYHRhu?-?W6^g1iv!3*rYiq8D_7DPCG25b#}l8@7hL}$ig<GJ$cN6VKkXU^zX4E70|XQR000O8001EX"
    b"fZ5P(Tt)!^>-_@&9RL6TbZ>8Lb1!aXZ*OyRV_$M<b7OX2Vr6b)XfAMhcig?}b{fgDF!<k3QQz)m0~U9Xgk{s~aFc{BBm|P(wvKnL"
    b"0tzS_D4GHZdGFq99%3G1&TGthlX;SfOJ-Hp4RH59v%WQS+lH#VL`FtNMnpzL{-R}GXSAU`vKEswZL=O{D){8ZFWR+f-}L(p&4D*F"
    b"Gc&ekruJy9)*EA{txadG4a~)GswL~zdc0X|wL-R{<us}?wpQ~eV+G|4+3hx!#nx=^>3C*1Q)o4-byw!2Wj<-fVx-N@#m3R_{pC&n"
    b"PV3w>TUY(Gwy@XQ%7i}M>h@;6+^n(DUc2AOeAJf4YHdM@$p*n{bnmIX*44S@Y?e!VwSEf&oG)kQ+SJaw7qwii*~ncsJ8jLJZ)V2Y"
    b"vKQL*&7HPf*^k!99A%Z!&+UahwuV#7Txm;tv(i3Ui;?~0XvysI`6;FSKmW)7sm+Xmy)xFe1;BOhue#R4*39klzyE7x!JyX0%)}O3"
    b"+yDNr;f6Y!+ABw!S(AmSooU_Y^%S0!v?J~AyR}$DN1KK9`^Ln&Y0WVfj%F<!Xa+zvH!EzbVGb>Ak-*`0YkeqhYXALT?pSEB|NVc#"
    b"Xh$0lZ8V%hwoud-7S!NbFeU)o-~RSDIb8bdkxDUgb8<khVML}J&})KdwHZ=>a{R03?28u{D|@p5Bti+z9s}xdX1GP?*~$J6e`&^A"
    b"D;M7k^5fHDzHnL@zp0pSP6nsO;G{GjpT2ohDx0H|eDUPCbaM7$xtT2i06h=X^~GG-nU&=XpYcblccb?{mWr(^fMTjoI`ky_qHmAa"
    b"H29gd_-?MwG<%VOxm;?!T1U%o3wiitv+$)>IzP_>k*+mE8`#Eb1Y}S6v{!_m7uFmJN#j9lhNJ1LNB$vSO#z)VYarf<UoXZhdkzya"
    b"o0)_wm`W}^GGT^AS^ECsMem~yVCnT*zok_rbn<Dx{e_>_%KWf@bKh&U^u|r6)4qc@i9<1(c!3zwJGK4?YH%z*FX}h7UQ_S(ZqD0R"
    b"*jECHL9e&(&hM{()4PqjUeGIv7w4ZsW#CakFBJ9KeKSD-xB9I+{bQ?fchiGH>cEbm$4dUiix(qvtbMbF`fxQYoFqra+DM(f(BK2u"
    b"?wMo67Z6dS(Z0J&11(u=4S{^C5g!^(&Ea=vGuJkb>1bOUXpY}!ajvkHwK15P)rYV2V{EUqM<mFVv6z_2;_->-3qQl^qx&5T>R!Q$"
    b"QjCixhrj+>Nc|ngP|jC0Ype}l6*P0^07&q{Elj;<jpfo@jFQ6?J%@o-8QUIA#teu6y2Ifs5UsGI6|`7M{hgY6z@LAo;;C1~<6|Dy"
    b"%3N<&3oI`135#+Gc++ji8R~%C5L%5<#$L>xwfAk{>zjdNt~DF}UOfV;VIjA=<wmP;oNIL({lW?GUh@&SkwGkVW*Z|D76UbQcl8lg"
    b"{WD@6S*<%A!xeO$p`Xy=leL}#p%1Ke!qI9o;B1E0zd1*K?O;>X($qv!9|H3=$JSP}9H;>c2g<HZfOKxGp}7&R6nkmlni)L9?!)^6"
    b"GJFSKjxBRGa<X!q^e@Z}7O@=Sor|GK$VgM|lm^Jhx4@L%RkfM9U`*kU%IiYDSf;<c8Ce+?OmPnw&*QnVnXQuv!l3m7XAh>u8YNP)"
    b"S8VCwtnyX+UsY{@<^D4-|4Zy|ak4OAQq3G7-a+2FS%^K%lwAygzpksWQDl*~=rkY#|DkeLD1J>RX4ZN=Gd+N4pg1(DiC<3k4sB%)"
    b"ZD4|2!#_lR<;b<QHYQH>AAity;P*gM)k4vwaAh%3Tgrk0$hiE`iT0~E2mTco4IS{^#n3?hfP^?Tkun8z0;Dv~P1WVm+09~U48QA$"
    b"v1H=iWjm23YG44onm{S5byb3;f=Y9(fSIA9NJr2c4ifQj2<!;)0Jlg7D~~qInT12a`pOUlk|hfnS;KV_N>p)Z0?Pydj}!k&`Nr=&"
    b"z+YdhNw1LiTCIPCuOy-H3#40bMF5NfmWNE?>q7#;B+{;gUSU)GuDFl9*6<j%<OwfkY-w&eC}_e`UVyyN=rsf~Q0l;)pz7Z%9?mkw"
    b"ugHg8erh563$KYx@l06~2%KzjAB-+j1JH;I35bx<uFWmYho7905{Ty<P7QL{b8~GVyomrU^8C6J>b|6{ph_d8a%bLbepNw2aHwn+"
    b"$jCv4oE#*85goM5Bv8}}aPK+HjmL+G(pJxbhImWjE?2PltflBMI|5o6naPCV3@uA(!`u$d<yyO6Sopq4rCO^M&;;;&czFn<3y|w-"
    b"{YJa3AW|dI3mRaq2~uC0MBXY*UNM!Xe_`(#xSWziLm-ia*a#CynN&$U#ch!u(v}rD*D(ZdtS06<$8CY0K~hYZw+H7OyZI`iBNha3"
    b"6pBarZ4rgTJh6}<5x^!udk-!GS`Slmn@r@xp91{nBZX+#8ECO1h+RJnx-lB9U^lKx7#Qj~C>Ttp;{BQU*Bycw-ePQ5iOa#R0jsS_"
    b"J(IEqq5`N88HQqLgZg1D%+*`c*ibM5Jui{=(TGN<s=7=p4SEj9d{s{@&+-#~odx`itO+Pn$yBf*n5xOjn9t1>lT9I&9)Zd_G^-v#"
    b">Ea3fNXzX}{2Oc#6}-vHT0d74pt<!EY2s<s#LIknn|LXCQ?M2k(v8`~hKkd9H394~Q#i@B>zz!$d4;>RPhR%KWmPl|A&G%UO4P-c"
    b"Am&C4%S9s1VhA;&P#kKx(k|Q%mm8f*>44dlL0taa09iUMbyj^~+uqYabz`%hf-(vU=K5I&amfNHP!|1t0|JZkn_*od3v*Dc;>S{+"
    b"A(lmuq>&DVFwOi*cSu^*7uEpeaD52kt_4&hq)8z#l!|E(RJS@?CaOhGg!F{(mZCmu+-QayMWxa-=4owUI4p;EEO-RPhL2=+ak9gq"
    b"5WE}D!<h}*{zuIv2NanNZTh^l0Ur+hK)I{^5tiuMnt^x@)G#tpih!;`pccZp82SWdOsWGC3E5*n2+zS1n+Y=uzQmO_G*@fFC~{>3"
    b"IK`9JtDpY~kvoq9C<{;T{Bnl-<JSXa@P?cWF;^=XDuA5h*8Nf|quTM9!fWPG!_CUESIo7<BN%uUVK!DP<2lLIpQfaCQsH-^Ef2Ks"
    b"=5v+B4K9((0So^1S1nn7o#ZF43aM1;RpHpv@#yhU)zcYq|KW$wTo#ljoh0UD>eo<z_!$7reAl#JV4SXTi{=d`Y-KWQmKvM`!1LtG"
    b"SyX#Pl)#u%N5x+~BHp*_hH)?GWoFGm-}AQjC*XqByidbk+KxqrBUd*l2jmfe3Xq_^(vpRD?_}{n8QJ(htI5M~59-}JeC)OtYA!q}"
    b"FsLkWCzQdluk6|u!e!ADDt&B(-y%BGw4E`7;C&r7FOVnAkuHgm`^yO83o<z0XJyV|-vd$6tt|e{a3eb_J41VERuh+>yEk{2t$w?&"
    b"!;(hRQTM8K*V17j!#)(pjZ=aj;vOWJ2T<l>Y)y3LA4!)frqSBytl=NnGfmn+<abs31Ag%l`Smk$C)o04$ism;QKXn5i{W<PY9kwz"
    b"1D3MJKw-UFCkIn!0<T>z(SEEj9_siV2}EA!?@Hcp0^nVN9$?ucuh?s)#ILv-+yU*BjT(f6&5Dh#uqR7?D%3ka0}30Yr12-lD21<g"
    b"7^W0klmVjL&)K3F(5gGm2SUl&F2s0%(?buI@chyM*xF?tm)%E$nLYeo<*py7)@!e;Gj8XokWwCg^^M;}7&UZusFh3*2)sh6IKP*%"
    b"`DT^JigPQqKr~+Cj=I%ejuJ2Fy^jI#_{5q4ZPr~ZxPDd}|7vkZS_N=HhJY15-^_J-?o<mW-h#QZ$x2|L1nii2j_^ouWr)Tk<&nh="
    b"c4vD=+BN(IyBHP|;=?%&hwWCljn7TP*{sM|54=0=tu=f``V+_$8q2rZ0_sYm9n{9t5?G#6O$IG~jHMl)g$@PuxjDC2&vMb?0_@#g"
    b"X(-z56CXTO`DKU_$`Bs%@K-ti=7jACDhl5frC{ML>0gTnN*6Hc4xkUFJaR#cozrXhow9KJVC?J0Z9`kzw&qM>^ZwtFYam5$mL&ZS"
    b"(~qe$LGeld68!t4&qO^3DjEI62t)_@G_T{hv3R(~LAg-nRTCO@9T)>E;wo#}(Xc2iTIXM~3u18LL3u3oOyOh1tR#@Dp*l9uOxD$h"
    b"j8`~Q_^Pl#E@Lhx>#0+H$cJ7HK((p@wgglNixhvwfc!+NbOgNiEWjbFRUV|DNiIRPGg*dt8R%Yq1cVP%^lR1s^N8pS2Pz*ZjE~!8"
    b"3M}~B^eS+npor-2<yS<-L*Z*!N@N^S6PcvHQpUI6r2Q{bDt6eep~x0-f`TLtWx7402)6Py^>;z14}n5o#fl+;if#Tl4%bvg;>_V}"
    b"<{J3QhK^%d696r8qU;|-->%2INy0BH93cKNunIm|DhO|nEE}`tFp}1XVC|~XkRoJM>F;=Xm$nMh^SG}a<{wdDmyyCZr#c!|stIHr"
    b"WVq2?!;8MOXU_|JZW*&`0y%3Uy#i%?v;najtz04Fi}w-2dAHWPYuBzoD!)E&U)=X<ckP>Nz1O<He@I;K-s_!K=cf00M`J%}Q%MC5"
    b"4zW7wIXapQ*}^e57S<S0<B1|{qGeZsfwd@N*>WlkI<gH!Cu~S48PMTTsh9y>mNYdX6R=^D1(J?vT{ED{N}Q0RrNYw=gw^CN3K!4F"
    b"U$G6>_(MXGAg~!oGbWzm16XS|s%QcYNY%_57b85~M;I~^)RES{Z2cykMfM3L5+P{~iFmh$fYOf~;e10rGdL=H@C~pXIN{K$+CLI("
    b"{Y;$kx%#J@UQ<WdO2tH4OVH#x2D~M&hfX7c5U7wbu%M7NTb7C@R>ZSgU5qwyrX0sd)Q2+WT7LwP>=l<)4)dWcSctSF-FDD3;SYE7"
    b"0ku8t?S^t}S<u?%PBL&@^1Sr0nT1^^36)bRluYTs0blb*NrIgy_yC2-zD=+8O7rRru%!f890)3BS_17XVh=VS%^Bd|2TXzl+y&0L"
    b"P6brC56cVle=^bkd<|;#UAuv}?zQUo?W;Te{`zC9*FJBzn!7FR2%*=LYFK}(xog;G?34(SHct;OKm3D@HA7xKCxZ;4Ea*0}4=%^v"
    b"tN<o%!X;pk;uiqY+E%=U{HM(ktA#-V@pd+x8W!v=V);ms-kn~h%-4PJxkXhBiX*iHA!26914W>KZA8H2EA=(Y=URKGRjsubEatYJ"
    b"p5vKDe+A_RKl{2v9!7ecR8;768Wf5d%5+kpP*3boKXicZv7g}iT-I66tTmNLN=9|)L0vq2l7{H8E_g;K6h%I|QmwBhsFqcYb}X0C"
    b"AY{1w2tprULB!HqD1|k}Y~rIViB^0L3LKIUZ7iOX?pa<UUnrK!$0w(iH^yKHTVt)>XtvH1)a6k2_fR<dy7vUNEha$@U4ld>s>T@o"
    b"{8~5XyAM<8$Sru3=R)8X7Blk^IpWV8od!WP7wiZcoEVqwp-hD^rL=e2v7}P@2p9~11vN!G;`h#G?!JGefm(P7!=}v`wwPSp5j=ia"
    b"3Y6kTTKjG-5LGS&>7YA+cvCnl!Mnu3n&5I54@*8%5jR!U3L&Gkn334i)xvljJX${t^L|S3X#Q@csPpDb0WKc`j^!<YtxROih>_kL"
    b"ytY!gTv<+=cyd$*2BU1{hd?i(Mxjo2lzXy9>nV|<IdbTr78DA5<B+c<vBJOz831Ws7c)^lt9*SpI|C(HA#YgshtiFhAru~HO$U#u"
    b"1%D8HLBRu1G<x+N#KeTt222_|!JyZS;t(qxMM$N9Nen9<qEA)vh~C4wpg3jaO`I$26+4-i_AhHtF}Qy4loQ2G5P;77a+MI_RN3th"
    b"w@Oy1w7cs?2u^9gEVA>gBJ@!Ng0z1lP6yHRM=AuXrwt06r-91>r>zDh+Yn5D-f3X>*|h7C%|5fcj<_`~c#!QrSXC3K6yDy~u2{%S"
    b"YX=;1GbeO0!Kd9rsOP8z)Wf6WIqxLC18h2|QAJcFe<^GX%&GBc*{ip~Lq}&bB%VOWHLP#09`#MBn3P9)0=flk5w35tR}!5f%~5iZ"
    b"Cbh0wDvDZAys9M&c&djlQd&kBklf}nzSp?)=}3{z0r45u0EL5WPiV4NFj3z)p5JV(!)~+Y)<EZP!CBcV{FY1_4sPc_9~2sZ4(G3d"
    b"%e>a6plg!<xf^KUo>_tXeFIGQ`l8i`rI>VQJ}Dey(i(j!!j}Zj#wwxES<-#SUn)@O+uE4u8v{+pfr16uS`oh_m`;#Euk2Z{a6xum"
    b";I4<OVYo<97Aa#9t2or1QMgoDmO7E8FuKAH7aYlgCKg;;wvINjwHYpH%93MQayAV0T$Dp7(!dkW5Ll7D0GeEfu~?Rc%VjETheuM8"
    b"MJn9hau&o|B`;^p5Z?rnx7Jb?O}%h!=sMYvbUo>qv#}yB;Lj}R*FFhY*_u=SlHV8h)8fFg<h?yQurM%bTSv{)<jsrX6F_g;!h)`n"
    b"S4%|sr<JuPWkUD@yKhx?QPm#4dU!xn0v)9hA{1FJ!d2MyUCv8+KB<Nkzzex7(IH)aKl1ANgAmlg?-MQV7kG39(4!z@tYMa4<||t*"
    b"`En%GwS@LkO9p^f&mo8#NsuxsBpxnsf`VuW_(PN8AS6%TgggX|w(v&Mk3g#1j;l(hLZtQpHP7JBkz3}g&<7)EExPa^@t=i+_S)+u"
    b"it-Mv>f(cF3QrvO(T02Cfg3w|yokeT>Re&6A#qvwAnhd_Xf;A67F!H-7M$p7dtrLxFktU<oXA0>wbyBlmQ5Awzy@xDh$ePzAMs15"
    b"-ZAydpTBy$B|c_|rB$ks){1E@=vWi4i3~9KPKff<k|M1G2<*O(ibv6hsFzxiv}o^rIq-fz2=@zvg5gF2TgoD%<K35|-75^h`#14|"
    b"0FmrkRLaqY0tZbe`OLwLhRH@TQ&oM889i8V_E{G3mRzU>q=v<FazH8|5&uB**}onvSZLcL_SuNgMdPLbw<HVZ;RitT5?#oQkv9*7"
    b"|AeaI1Rze3&$Ub8sZ`vG2`J?rA5x%3i?tfVB0rIZQFvmkgJ>sYJD%v*S|ycY5zq765-V><2ZGi4yO5lU9{B3~qFrFvX=Y+BC}s)I"
    b"(ndrAbNF}04wL2<T{iH5oWdf#AjE9Af5|Wp1wdsx@|p11s4Dw2@zOZzbte<;Q=)EF6=Dw9BgJSHA`$NH#935Il0>3*FM5q!IXkvw"
    b"Wbk_$|3#~5EX+XT8^;`PW}r!6<Qi)xjss7`!WE}W15+Ct--WO1LTL&4(-P;{73`tqg~JC-S*<pkQ78fl3e>d8+5mYhp~qUBpydnn"
    b"5&q=-Pg=8=CZEez6Syi9AwDCPAU!)!xt8Agi4fw_>^#5ckX8L~ED8Y<1DV%}Q2eOSj<Z(vGqx}w5FO_4uiNOc*lAtg;i-xuVuc8V"
    b"=mOZ-OLa4$tr1;i@jTJQO(h<Hq{RL~I9K?dC*7K1iO$>iqxX8TmWeoo<PfaO73puKGlC<gH$FrAsZLlb5nd`j8C8c`FoE0?#}2HR"
    b"wfaRC<z&NGDy=2Ozpf^d3hYuoIoIFC4wE1mte3``Vz5P!b=N?5I7icaAMvZN{1SB=eje9}7|Ie)4c5sN{G*F7z`_ZzV$_7hKZh7i"
    b"F&_aR&qy07w9>Kanq$ChK8GBq6;v#<NK9e}^RrDnxls-^26S-D2OE*^iu*&q&Sk~`HleMw>;TPyi=nY}(24;(4FhxD(s~jp7%&LO"
    b"2N-E+$KmkWAm&_1AI?ri$n1Y^Psh;Se{S;y`DgF`(~^hiysu|~ms-XG!79m22JC!5Aw`$1-*PY}WA&^6&0(ah@kU0C7EYYY%Qk*4"
    b">5~u|nn#pqbw-Z~*xgZ{7csoT;+WQ!Q+qrnJKY2oW$y5y0P>FbTJ*k_ysu^N>#_Is)H||RqOFmgt(ViqX7089#w%aQ`_4EBR*Kc+"
    b"!*v3gewWE<TE-t^yczx$t#DZLaq%bSV}ToK>rQX|)@mr^0`rm--BzK`R6^acdmmerzXMT)95=tMywx0gjv*M%8W#H0f`3-l5Oa}8"
    b"^RT0hKrmfvWQ|{EmF8NWkNL_(*9(npC#pjL^ku_VQLDG#0>v7SCILYJ7^6qaq3jk40(ll+0ca<C7ZkP(yMJbBgZPVG_<JU=UFm@Z"
    b"$WpRgkfVoxWx2DBGf^tKq3pQ2c=~af6)8TKC=So+ir%kZ{ZThwbFW2pwLpd|9jZj)oQaS*xt>Vs^^bs-1E8)DXUgFM@BV_#1_9w#"
    b"u>Gkq8}nI}&@+LbaY_<J6jwuU%?WH!D75R`2->aE$^kTfQ1?<oSO|9kxR%TiXw^R&usY$-m>23?tXCqVGy}GS_f*<~+Xyalw0K=A"
    b"hIcBts0(L&0Jqqf!7|h_Ymey5FE%uO3J)SEM3(Vl-$N9!pDMa{`qfRXNy4R*2t#hThKoGn>Yzi^zPU6|<<hP?wcN)}4HozB8w&&("
    b"w(V?|fQ02U?^8lO3HQvHS2{1G$ZU{I@*B`9`3s*FkgqRF%k&ITjR+Gzf9m8{B7|z9KpLa$3cCZ6&)gr!kDp)Mc0m7M&5R{-%b7Vb"
    b"W@qSdk7H8SWJat>SPC-#hB^n5r4<MPFid4BJ{m_v2jL<5mWl7YnujrQvlw`TU|N1aIznQmmcJf}(<yR-rbj7vxiD<0kcffJOD^I8"
    b"ayWO8{wRPa6aq5?gEE&W`ntfcGCK?NNk7O+j|C4j(qqv>ZS?GKp4Rj<EplYvLKIhV#Wv7j76LM9JsKI+2CcpqV-wZ~a&Z=2kik~|"
    b"2-Q)ICZSqnyLjz;93bLz1@~k=!Q-|pZ-g*1v@6v6eWYz(Jj@CCoY9-BY@pQ}JhO|LRzM9dI#$nV!H_Qo=~bo^Z0U;RV6ns~ip8yu"
    b"4_Ba~Vgj2-3;i9q7kJ>F#0J{)COZ~mv=V%e!z|NXuHiKq>cJ%sZ$8{d!8K*fW=W+1S|}>PoQ0ko75BSCd20?ah6*N(3kIqgWHJd)"
    b"jc-3@UYJ%abm_psmZ03UM~-O)4Y78YA;@~GWGdo4A83UN2<@2+HS9?sq<cvb<ZOT|54{Qhf)4?HjDe-oG?Sr*EGR-?SUr}CCMx6f"
    b"zB&LQI4KFD64RPzB(5gV>t=<iR$yMz6yfbAYjZQku_N{xl_cNUc$YJ>!Fq{~ZYQBtYv($&kI3wNjWd{Nt<mr0+P&KxV1Mc4j3K2H"
    b"#JV7du0XzW&&NXtrD(Ks$jlTxGDQPpmCTG7TP9BLgL8_E4;|A$?L6_nSq}X<%KUGgwYkLR^Zv)N$D=2uO7MIX#Lu-38oXoUPT(`t"
    b"(tCDl5l%V&<D->15rg+jm$+0>R7Zt+-^%0ZaJ>|^FG2pD5zBi^d{*1$v)OIo7#J6n!2AP>0>a+CKzG=Ga1rDs93)P9M;F@%c&Hro"
    b"f=1>WNZ2OzKR2Eb?A(>V69sDYA!H-vUh@}Po76Gz1WJ<3D&?u<q4c<m;-dK#Q80G@kRWE1`1%(Jkeq@76U~l7K14Xri}lo8TSI{i"
    b"-jbzVSy@j0SyoQ3Roj#_T)`q|D^=Pv1SNt7!U&Qu#~YD8%4fUE;jUwVJ|Kam#1+aBh2z&ul~c{VU9u%Z){uf^F@qzNie_*RV@^ep"
    b"4f1y?IGK`kl72scpW<es>R+X+pQ0OOM|2_gyze*>kBBI!Cj1jZ>11)~CW6b&7m%b9S|BV5KkU|))?7N?AJe4Rh(4lViOM7jmCx%b"
    b"WhXO1);2Mn#>^Pv1B`}Vt}JvccQ?EQshev>`rI?i?gXoWI0E`edV#-xdM{I48~;D0f&;mSIw_QbNI6l!lS<XW<0lOJ;`KKKm0!Py"
    b"ub!b4tNG3T3pakB#sebH&{!#DfKxE{K1yV<*?=t$-h@vF%5H8h(O$U7$uZ@&)s#=Xzp)bi#OY6iK^;W>vP4x5n~2OwN*L$}fs$BB"
    b"H~(sa@;xWQ&PuLm?O#1KT=ghIT}qzRHs8!f)}uU)0xpmyrA`&wFm=*^w_4%eiQK{aHSnRCR6_E3cfF~A_6Jc#3T~04gN2+y3bVnK"
    b"icy7&fx^4Wmb|h%i=q{&oYs!R8EppsA$XpyfpW6PV`a3toHATd4nT%d8R>oq6o=xrL)~ONJUE7*%;X>jKpI90Tc)prR0@Wb%uuX0"
    b"qT`*GCx3Hz#oswZJ3KKs;*+#?x_87z+(=KAk-q%X1I_#D{l2l+80(DwA%A_W3g)1A#%moZ%v(JXjtZXhqmURnn0eP;;@H*g4xQtd"
    b"9F8hh&J-lfp@LK!k1VI4-<3Sxh@+b#B^F8;U~}q$f`w<sd@wRV3$@1UGp(W>X-O_kPpE=7M9T4FB~vawz11jc6^dA;KzWpowSS79"
    b">0zmm)=mO#eM<%@Vva_$sMZPvY)(8cc+bn)Kch5RQSuG-Oa&`m{fg3TerNqtujGkW|HONGy0bcCoICQWt2m0J9}lg7k2IpekG8?#"
    b"Xj4XA$a}~r?F9SSE2xaR<UK9ytp2m(d*fpmNW)RFOJl()KoA>dL435z&NA%$w)mkSf@kkII1nbE(k}7|;G!Ur7C`}lGZq0Y!oiF!"
    b"Y~G&<V`8?}Y_`k&?zQ#<v}v3~b7UFopvxJ4ST187d9}pUq{89_zX9Dx&|e@nY(^+U##_X77d8Omsf0o^d5=_M#_2s(aB>oc6-9eb"
    b"MRvgiuuoG6Ds&u)va#52<Hm|YF?q~j2k5sNZiRe4ywdFQB8n>*qgGQvgkja)?AhbL7-TbA8H;sZ8*diFb*ai8sLIG_2AG%w=2r^X"
    b"R4BAmh*-?XXXBQD4?`n$U?W5@G!RJ)Ec?LvX=LBmuJA||&xS##+D&f-++?8H2txPPGfwq#c!V51uJ7Q~0^mC!Erlr-qbo<EC6@~n"
    b"PMl@r3Vt+ZF+A~2Bz?zo0{TRdek5y**$@KF#Is0curz{$m`LHI-;LlJ_)$?_3~~*R5kp^TWCAg3Dh@=R4^m`^Z1+NYb>BV!P(d5C"
    b")fD3>B+8`<`3~}#FhOqyo*={<VHAB~G53%+dekHs5oJY7JU)>pc5b;9C{m2VSI-nTE;K|zXKKvX5653gB{&3uDpN?g@|+x^XN>hI"
    b"Kq>E4h$08Cjo^y*cls*4yt#oL^yI_oK6cyyY@C#H6dg>SNVTi`7~Eju+m-98?`{EccyvkSIGR%M!x>D}CJ&kxwi#y#APP97?%es{"
    b"R{t&l_Ffm%*Z&N?E~>9z@$0yCbA0v_d^<*SlhYO4-EkoFcapj~Nk#QF2>11;_TIuFdvDN6yL<0lIYsw<F=}siH{nQh_*ug4m7VQh"
    b"UA6Zv?44UZ1~T~B&5pg7cFfsR#BM1LbyuT3tou{H3x%rNd<2~0Vu<JsSK*6gPs}U^xn-O{8Hoc|8Vt&r#nh3wvm-1cdI&iY2yvni"
    b"5*o}KMUhazKHU$tCx-5XQ=M2R$e4C+d111Pp-)kmC_J`+EHpY`D}Ue9B1u7hR70Vp*jL)W3j4X_XeT-tCA)-@zc|E3wpH)7Y9BCi"
    b"W2q$rF#)L^Lk@|}M-f8vzZpLy^6#XcKgC>&JD6*9gDz`RT62w9fkAt_K~Xhu3BMR&-Fk|$ZatAh?djNS5wI~XrD4_!_!r2y<5P<G"
    b"Qh0n?{NyEa>i#_Tzb@tjzggNZdNwoG%{-w=RP)<t7TdL_|H2TJ!+y`cu`Qj3^&uV{-L;m_=Og#C{I(ELkrcFKpn6RGlYnQYGz8FC"
    b"N{VT%m?u`JV6J$~Jg`vo-Z0X9Mmm1ZE#-^CWaR5J2tT0APqhIY`g9d?mMs=y$9EdG9hEq-^A3In8gWmMd|-idzSAg+hEqr#p^O_|"
    b"wg--nn~oVqKm*285}&vUy$ATDA8gZEQ?PyhjEv(0AX51Dzvx@}Og&c7-ucc|(jX%GUjJGRygxZZgE+Kv3SZ#u;ExE5%e!w7j!4YQ"
    b"uwr00!)Y|`F$W;le;Ah{vbMS=tPts{1bP}npR~A7N{WQ?<Qazrork%1aB&C7vQUa6%X}${EIqH{Lb{kPr;j70MwM6NnOiinM0~YY"
    b"7HxZaK~X&6sPAKWc;Tzf_LAMQl}quF!OcOU4_Fr}9#}%zDV(GfzyJj)SB;55VsSqb_aYF(Ld<9kx`Lm2u;Ee*8EXP`Rl-FWv{CGl"
    b"{0NJ#>__p)xPis&;eOs9WC}r!5P=;Qa~{#>gN=g`!evP)36FF>zfK0YLyVoSBu+hLErS^e4i;;~Rw+wx{=N&G6Itq?yGotPQm=NE"
    b"ig19%cc-!2f=V!?sJT{#2=R{rKy3^~&#>J`0pvIi5OtRDZj$Jhyw*;|f)JJb{CZFQ{Q_aXch%1Id$ss+$F(B4`b{^}?sTG;S&&gY"
    b"#!!3dFK&S@o(ha4Dk*&rjPxKqE=5h$sbD6E-DtaqhkZI{_OYP-9Q>xsXgQ4_rO=Yi3`B>-8I7Ys3_X;TaWX9qcGAzD6|e61JDUhB"
    b"|H00}%EI3{j^h}j9=yU$Ud4y^cvpK0D~akCDOoa+!9i4h$aEe`<@xcRJ#8;Rowu$Vt+1|zpI^jFzRLq6oHCr6m;!vrgUwj2EW9mm"
    b"Xkc7JuGy)n;ZWIVpicu!GeV2*_j0X9?dmGW+BExfQ`66|$8x$eb9AO8W_a4KWJY*PsP~MEFn)hllBYDNks%cn1Ube1cx^6&xwhE4"
    b">T_;8#2t$gIpDYwN5SeI4CI6--0|Fpp|B)$9~;J5!aJ7Z#VUFj=r)w0FNc0=nAsr_Z#kqaK%6rGW3xgm6e<BDp-|E=GkoIovokyN"
    b"h6QD2xr*ZoR!D~c!w*LtYQ^vZ3>BSP5#u;2?i`5^T3`gw21@uRI{}vliM>#lgIL2>_RpNqeT0hXO<YJ{^jtTQZbNUj=<8Vx_%|ue"
    b"oJUnHWXPTxj<H^^TnAK4<%hJZ<DJ>-s3f&6#+7nOV93B_FyF;%Vj0@n8h(F`0UNl|td*ZW!vKbpn=FTJ(vg=)o^(GPJ$VgJl5~4c"
    b"F^x}CA{7ZowJkta(bdX`MTMns3S@64B2yqo__LyeCzOkrko~Zav7>5;5v0P5B*>p6cW`+W-VDWtF}#D1=Cz8s7y~g9GSJ&CM8V$d"
    b"6&EeAdCX(586h3weW3POWUo{<6dFv>!8dR@j@xa3evr9&6dCYsIBaTE5F+OUKXmC~Brf^N!z8t!7#%G~r#cjQFRwuG=Sc}?Mj_8_"
    b"`4%@<jM_(0kfP&+!@mrZjmbQ=BY536={jB089DWsjNV@A?1T=a?^Kg&Bm^cV-7GX(r|e1T-uTIRN`Wb70-J}23vvGje(LT+j)t7t"
    b")F7n?b;yO}jPKqU*@S^5U4zE`!k7Te@0NGWq6SwWjvp!8nMm(MiA>=!x<*q305Mp)qjYVqR-2`gwm}AhDWvbq;xAA|dA?J=EC`W{"
    b"W6$RP6AJ}r1#NHRmHh*>ClfDu^v#pcB23YMSOXLJpOp8(acA4;Q~gZQsNQt>7OIj05QBWN@sMc2!O`fQAGrd;w7&~AUaoSlDG7q#"
    b"A%2fc6<)CMQq+O0M|Qd##vp?`b_8cpx{mUA!eS2zbl2ZF3EXrOB;Iy!+Shl99pz#E8Gf$R?X~pwb^oq+-=J%Jx(&TkyK7v=H=)eY"
    b"a>$K%0z*)i4B(U72r=a79sVyd=%@)4yjm5(cOp9$X)40%_sxrzf^q*yJqGF#k=%^~0itTS?r^!OCc5`mU29>hF^)-&C_K_SX)jv!"
    b"ErzOcUIC%Zq+)Wb4QyjI(#56j)%s1X*VMbcoAdTnOG)-E-=BYSUq-ejF8Qf?cl>B3=1q39saF%7n`Y}uzq!7Oy9tU!H62AYr|QXx"
    b"X*X+~K71bH6|$6eG#Uz$0jZs8;^w-g-?bYb^lq!C_gZ)DUaRRNZ@Ql9bK|O|*BTAHx~dfe7>9p}Jn+@vbu=i0djggq`sjv)=swcb"
    b"?Z!7&86WCYAKWG%Id_7a9(MaRx^=#`J`miL<}8BM88n;p1jN)srjkF4X~+vSSE`|m?Y)5d$FcR95mgiQtDDA$R+F=C(h9{LG$_n+"
    b"O1iz&A#_+#s~X#0bnPA4>$TZ%L<wtjStu^8JvFqM&GhkdV(8P+-1^h`?PCJxVatLNF20@3d~U3slc`AEC?Q@a#1RGY5Rc0cq$6{%"
    b"!7J}vhT|8->L?|EHZ-z~$pQo@YltC&Hl`)!G!+Il;{~W9=Hz|cc#Bz9m3Q{AP#Jt4Bt^FXFEGxyjaRTFP@hWBX3F<tjOpGA`iiG`"
    b"{@Rj5D{G5smH0G$+h11a=6M%IAt<I3E<7}r240pxr4{Xqqv~TSL5B-O-6+AiN#vN{DavuED)LvCH|WM%$9;$zcu;m+_O<if>?t@#"
    b"sKKZOLGAg|MY+X&WWS@JyApVJ^sk0+vw_7C*|2X9eevQKE%WdDKx^K0VA6Vr@vA7>PsGKNNn%b{t)`X}N7y;-y7jTu)6TDI{mT?I"
    b"(x)u~vlp#?cPhs@+i`~4e`w|6n?ZhjTFe(tE8{m6^UcZN)EJzU#^cjBZ%SozbdoQg9G6a@1?Snx{tkbEX0U|nBVDBCwO9UMI!t`l"
    b"c}znUDCi8uwU*vDSpc@J@fxQ%2d&DB6K3X$V9QBODLX_ItgMNJX*CEJyxrw`Hy!Q&{x7X#tiA(2E-lMkd^c7WsgG3K8f*X_0QjPN"
    b"^;kN}LPK=L@(@#{U|PH3hTW6AU5)fIPHBii$!LR{nQK#Pz|M~5n)XN7C<ZHQnEf|T^9vkV0VuuKfNi@;w^#gwXe@EROrXKH)G9X9"
    b"TB2z`EyV8z{=PEDYw^3*WUig)S(B-Jc!Gs`M5E$K0iS&6>Mc|by=Ppt<p9qx#nTp+oQof2{L%4#y!a!I)>VqF(T<^{BH^T2Caora"
    b"WoYbD=KobQjSsAK1{UmWgu4di)5hy8#igm5F~J;#Yth|i$rn_f`3QEjvT(+8)?%20jTpetc_-6Jb4JGHWT%2+@kR}MiNU-80afum"
    b"5ruL7J1EDoa<A~|3<`+mh_k<tz?U(G!wqFrE1q^Pe^9ba&9U6OOGFZw8z6h2fI9@q%>Yv)a3vbWt)HaUqwfKMf95Wv%p<7snCr*8"
    b"J7qHfO?p@M7rH^TS_~$Cp~vVthX49s;au9d1q!z*`1lKun}g>%&gK0@oQ1J;rnb8miz>l(hy{eB>S2Rg;4w^)74r@UI6)gj%u5j7"
    b"slo6uMp_f{d+-8hdWr$8(iG_32$xJO%!xs_#?xGg!odU;-0e|Sybc;*e1j4u7cMDX!QC3aXf5Ts;VG<-8J_4#+sasbt&$=p?gKi3"
    b"!mr81tYpl3nqtVi7#jutDnNuUL6bO8XDdb(meZdJ4Of2r_D1}O_A@c$5HY!-lz7r&A*tq-aNus-T;J^m)JLbFullY2(Wfba2J+Db"
    b"f`qDQ*lreUN<<jQ@{EuCLEd;)tYUzCYKrclWk)1u=Tni5DY5H*JeAbqlv|kVpx^e9!VV&>PDvGac(6>Vh?CqxM#Gpv*Td4^kJ@yw"
    b"(;`NIAJVbQNFut1KVBP=a73MzDq?})y1cTvS@!JZIg8E{PVd60m_(RKH3AjNbnl{gKRct7Wo2%|H9htzLtIM11tVWn&UQ1_K=BBd"
    b"`kz=(ZgH=-@O_L2lc5YP3zA(JAMU>8BiUElzmhy9c(lm@T(r1&u<o-c{O%jA7|EX{^n-TFLvC^WIimK9Bkf|NC!~ocoi@0l$(?sc"
    b"gYb`lvcYTHSPU{2@IQ1rktY_a^h52*KD5`IAn-MbRjllqqbw(#oUDX7fbWK+8RE@LW{I3VQ)@C0q9@mLYsLsuA->f%3we8>XbKiF"
    b"qRIj3-kPC_K_s^3{gTy>GnQ*f&b<5BJ<aEfx%S=3NuiXxyX>Eqj!U_2qf@Ay6g?zxW>|(%NTL3V&?6)=%$=iNS0z9bw;3(ba3<Rq"
    b"&j!ZgyZ>2GoTKZTs{V_W=!F!tW0G6>dV@l~-~OULATYg>`a4`SEY*>jo~nkEAsJ7Gg}J_UuaJ*t@Dh@Dr3J-Bn1qPO8+o~k9#g=h"
    b"9+8I2r4o?Q{_#gjl_3q+UXG20kC*Xj#OjV4m(sEwa<VzBrcM(8WzFF_M$~X+3$cqtOu4-Zy!KCP<PNxV>kA!g1qTv=C2xq-)In$r"
    b"Z(vexNYJrUtCx_FhCq_79C&RG-RmUqC9BGN$>lMVKOq(rcef3$5Q4!seNa9Xffuok!bouqoykPKcKsnd((tbFizb;D5`b3Fn*DCk"
    b"O`p$pCeS_eIryu{x9@D6XU>}%%<FqMHTkf_HK3p;9pVF24r*6i`XaM;%qX3>W^6{5jRgYjnTrWtqd<u#@g^NxTcaI^{PSGh7j+@n"
    b"bH0N*v|O(2tu+_>i`tgNF7rb?QshA=JQawMS`~f>G*jepDARYd2o&KQ?dKT}Nw+mRHK7E=vi85Az2if*j02hslZN1hAs;4%GJ35G"
    b"{Zp@vr%Kpbh(-cS4~Y<^8!1M|89?!oPsNFF5BxI=%ox#)4k!x;SKI&CD)YswW6>Q82=8f@vZXggLF&U&!cEmbxiOO;+@wMi8jCTa"
    b"<CmUolRV{$Ta9uUYWLS4u5UhFYe^D#hBMp2lh|EXH;GTuMRZyVj5QUHJCBC(UhAJGF=ZR~AwZBGuK}0xMy4}dSpzdjeWLU~=+a#2"
    b"XK|Kbyoi%gDRw1rScx-lgdxNvC?;m)oq8nBI7PKO+*F$HvT{UI{3D_<8k{IZ-_wb})Qgvarx8ubo4sIYX#42hT<NgX+kM#b^!{b7"
    b"dGm>mG3j`@c3r!=xzKNVdiU~k;*X&4f7NJ`k<*p=`*)}LQZX~LzGEcPwx~e~IwAtzn4@cz*y6~-E+ryokEVXNt%=m%JW(G^^dxFF"
    b"@lrQTpU7tW&C0P?e2?7JK*wk5K<EyjvIqm&WMwR;)^MLJ9h8}1ZUYw#3=&%6btNBQdJINbAQS`DWzbmQHH|OsrKpRtWH7n)N!fS5"
    b"+0X>ksiIUG{p|v`*2c<I?9fHUBW(ie2tv%n2dVVY3~URcAF;f7Ym8xDgztwlPL5BAj<Fkr@r@r+pVfYfadwBj^^u=cB7)of)xEMx"
    b"tTcYm)(;X76T3X8(%dOUX-IMZM?W9w6XF*?0>)ebFOLQR6^eIS5KaY^O2P2n?;lH2{ps@5({Vh>5;eGVI0K2xiQ%A0<(5$~$Ay!x"
    b"sqDx^hsk7OxGa}W6X^tJ`1M^lE<d3b^4oI$EWbU@?`kK?I?*wlwQ^u`12o&fgBt20BltN?3K}QoR2D-W#7T-UhLDdtM;A)|R1=DE"
    b"t?>bdJw^e+6Z0`5a)y^#p@%;D5Q&>L?iYM93BSCCx^Jnmjd<?v#k>g%0|uo`K(jr{I5xVXfN(*VY9Y3f<zcQn!R+V+b7Y$w6(Z~?"
    b"cyA&A$TxT4K%b!hvAvq3v}~XV&L>f%x#H<DD6F&Dp{5A7*+>I~v$S;RW`>u4{G6>pw1X#`Be~I@vC{<kOC)6hy!bek3S4-u_KRYL"
    b"@-tp-f57YG`Ts438s`JD2YUjAxwUftXcWgT6f1!(1Is>|x@S&_uwif!_Y&FI5+v(Jy~i=r!ifVZEPSW&67#_6!e}ev%GBck#zcrU"
    b"Vc~a5`lEm}2d@>^jra>?UphWhqbfuqd~v4qQG_8~>~R6;{!G{0vuxMhQH#gNL3I7EP#T#CJj7_?f#bU#-;}peVzS(uXdRgveZE=K"
    b")plC@JS~_BB}2!R0h^F|2_FbnL@>#e(1+#iUA^DDhRGWVlydhnlFQmvR%@@t&Adu;1Io)zTx~6G>J`emO=d3OBzM2{w6#s``C##F"
    b"wxw_~Qo52ZfVbjTu{9s$G7VFS%uU&Xkr!GH8g)l8N?-u8=xjh9+{Ks-IFZ1hP%Gp$-)(5|kcj@m3@!F<^PQbDX&lydw1ojvA*r*L"
    b"5>doIg9h4!*2cobYnpI^dd=LYo=W2TF`|lTZcvE#u<$eRAPABXyLZ?1?`lV%diw$K_bY&j;NKQ+!10r2VT^-4ORBU**|3AGK0f7A"
    b"?C5BF8Uy{0U~C*+F}IvKMv%meP(g9w%(wRe$NN_Smwp?>m8kMbM8Eb=Eh4o0f1gz?SfP~ga5<#$TJjO9pmc7-isVS^gA5PCd89;I"
    b"4Gg68HB`*M5lbBje;mHjcN0#i3bh_G&xNX}GK+gRU;_6C7`omNzRqcCjNAH|9ASI9xWAS@h<g93_OZ36AHVPwbhrqrZA6_wBCv*g"
    b"cc9FC>g9S(!Tf^9R`PS;baJBOmAoI2(l+r0E4Wgk;SR}q_-$uVA<+>(SdC)P5tI*AnK?T#*A!h8Ph=tXw2#7E(RVwf^<Tg5f5woy"
    b"-%xLXFYWW6B?PP(K?yFBf1cocgW{Wwk`jx%QipnDE30EeaZ2TK2ac=OZ1!}h7eAB$%@&zvY1)aF=(ZI$GfUm^-!_pdeOG<vpcuSV"
    b"amN4D-1b^E;2;r;AdUV0)bx7m(?7>7%N{sdY~+B^mVbJ*@dG7JAC=Yx=9>j&BYYYt9p3-Vi}%k@q&WA98ej;^KQ*m<3KTW5o?_>3"
    b"{eNQqg!_K}>rao+w~WiYjQe*t-88chy2;6TD<X&_ubdlbteG32WzA3qGyT#<>?Fs_0g=ql4n`OrV0nmcY+tD;3q)XANNz+F#TZ{6"
    b"%AP_TFxvI4$-<c7Jy5RIu4%3@#$sVnh)@6X_1$IbuHDdTtv=bZa?bN&m|@3%lHx9#oi<5%ng}uyW;@}NJ+!Ch3NMlozzRznnwt1L"
    b"qSI;LaI8dDyEZLK4K18{v|6)4ZHZ%tfjKqMxd{DoS6c7xN^?MM266S#1l?wpBTyW31$wphL#W%1n*G#oX8T2J!fr7@%^Zz<-%WF="
    b"T%?C%leXiGce5y;v!hhJwiZJX&b{}%L*T2bC7SJi<L3Ih)wolmT&U1^1(J1y2@El=b4**bFZCF8D|0b?)~7!r%~exsBIYGej4u7m"
    b"AM$DVPr2L@@Vmf!=0K~Qn6_?&jnRQ2x<sR2w{G+c_yfcf8mk}V){Q8qe}w7{{qjrv2)weFk!Ah(3VSC-;29GQ=^)hJ-S^M5$F+^O"
    b"ybi3jqk+1Mc?z&aUXl2?P)xJuKib0SK_MH}RPjt(4i{^kV<xb@!ke=^=H#7I3{CM=!zcvj8P@4s*oAWhT}o|_$NprE)>Ca}j@M*_"
    b"K9h?=t`*#>(7|s=YW9dORWl7|vr@AlMNYUt=-tg-?MlCDU&BiOr<N>;`wODu58V$r0w#;6;^L}YczQi=UpD)?gavCz&{iZtxeH2-"
    b"R7B)Z;BTBmgEIMNzUlTKs`yT()5J$8o<wPJN=et`i-!|WWwAGFF&&s~{n5)XOT+XPV^XSOW5L(X%-4RQsD|Fj^YO)Uvli#gyui}l"
    b")slEc=}^A(h8=Yfy`o#TNBZ=ML!)&Lgc&|3&SHX06Bv_i>x?{|ygJP%b0oUs$5B0D;GgtWGDkY#U@5VcICBwqK+P$kj_c6ZsDppN"
    b"9v+VoEei(%3aySRY>Z$H)0*M9Zzzuk@9j?as?}*-BR`I)g+Yw^a{Bx;b!aH7^~{IswJC6oXZtc<OMA>`OUGwgw|$+tYJF^7Y0dUU"
    b"8`h!rvE6LlXrJ15upIktj4gqm!?2}X_wut0CLZ!$N1<E3{rw}(Vb@yJSJr6a`3pC?_Zip7<N6_cr!|>hadXXJiZ#rL&8PkJn7wQ@"
    b"B1>&)E#w*9o%8}*Xs@A9+<z%ncw((NI0{YZPu6+?g3)XCMCJ&0gxel#AE7H48RJrNG{N9N2uRZ*=wLI>b+4{+a@I)#05(V4{#~cp"
    b"7kj@3s1feM=&L+7ftuEjAhK!pfRcQJRAMaGNM+a;rbI9R5i_kqCy{(i=kQ(2)C?yJKuUl%M8+3~l14Fk117fSjEjK~V*`F3h1H&i"
    b"Krei<N4MQ=aY_M<F9ehVpZ5tfTDPlruk_Y+vsys+bPUDJKFSWmZl8hk!YGEuj6%LpnNOg|YN)U5CpsPs9R1P6>om}?oWd{ZxH|k&"
    b"2fAGAQ{4nYj1)t-z$4X<E`Ur(pZd*I%A3cCHw@BLa^Z-(U8%t1z5+DC5u+09O&sZl2fdAW_8jqSY|-Vi?or}H(mgIM(Es_=R~et6"
    b"kWMNJg}5wnV+ysPY@>2XFtMyAgEUAPY3-4`-2H+7HR&$O>w=by-pgI&>bc8)?qfgKYzclqSm2P|-bKByJ=(LiG4Tif<0(fV(-HNa"
    b"TyLQ9G)4TUDBBUbaKS4w)R*8v*kHJLPEsbTVM?lSn6^hm?a`^^5dSJ3ACtO4`E#(vP)qP~DjN{DCy}8b;@QabJxgmMtpjE3+k1^S"
    b"avRAMm*{xN9sw37APUARs*BC%AmsW?O1gKCX~KDu!fR{4x*J#&p~amEw;EPX1M4~1NQ5>U$#(o>oqA)P?i{ONG>49L8ZlNzd?ws#"
    b"+*n=a7HlM3LB(cpYDYmYT>DA3DN%%pSw#p$GT2^PajHv&&S_{>*-w-eznp)Ap;{%m+I(GLHm^eAIKt5@nyfv=SrRzOh?IND1U+LQ"
    b"0*1uS8%XpDJ!UCa^C%fwp<y<B6te@+-hlC$Qzyt7y&VGIKRSXL{s-zp)^KjFry?+#_EM3zcV#@KNo@-|Ug53o8KERm3A&ZVz&kAX"
    b"VUpCx46qH6a|K>{445UNh%_r*gVa{nZb_=6!&YmMD04m;0px-IP(u8DjCKm#9R4?52Q*L9u)Y#MwA|~l(pp8Kl(n1iKz<TaT?pfN"
    b"J1>yUaT=eoLYz2LFYuw4!OE<sh|7}7;wlbm0uR*^XQ&$;7Yc!TkFwL`qkD@{F<%B~;g#F>qj!r3y$rU&eLvD6(lJ%#K9i58d!tjh"
    b"Z&$kqt%A>v#T^Y^IUkFn1Tk)vulx3a8<yfc8v<JhmQ%y=`!5cjX`c|1vp*GG(#;15y~`Q;iobCZd<g@gz@u6KF%`9?`dcK_L3w}s"
    b"d#XM9sy!ZB&84QVp#kmfFi>-6pX$Jl_!rTG`^#<Y*S%1vqdnqZYFm$iwp_UOiU}eiVQ#aa6deWz=LEC^p$9M@3ExnpM1LsC3rl;T"
    b"e_@&!bAiYDGA$K88QL>@Rn7YuQiFCubTM+QEo(@*0_jQJTCa9>1u82EoT%?mMs8LS-_jhRQs(1IZt$#NfIfmofo>P8LbF?;1b@mb"
    b"AqEQ<3SV9JTR7e?jrD~d>Et*<7F`y;yN)Uv%pR!MsARHCiwn^g(4?S!o7SG?(DZFuO8VX=go;2c?RmwXwQ4+BxyA5OdCo(yMVd#?"
    b"JNOnPU~-pv#sbe+;5kT@3eijkio)QVlacAU-AK_OB%Y8iN$y1f8DgIt^FV(AB_xGh0{bXznb9W4<TDCm&v>)FS2~vq4C<@jvp|~Z"
    b"T)77-go5v>P=tI4P~yBHeB2JgrX?|~-Ps}>{FGssMj%#x45a%KDsb3jSfXP51AGt0`fFO_FX$_-{wOL9|Dtt(R?+1RbSPBL<`yPF"
    b"aUx{|2emM?Cv<B44`@;F$o3h=vwenjHHUTK&W^jH-h5359~JTu&k70&TR%)%0r)SHGxXsK4N3gr-NyyHkY_9%j|thla)bZ|pov?!"
    b"=z3pY;pbps*?6%e_w>Ns?1GlbPl~&v#e<Ux3xuB>i2-2AIKwyhPU|W|D@;5Qb)N%_XRyNihGrBCKxk%3BuU@hOC|kFg$ROF;^bfj"
    b"bW=E`+%MG1D-<|Iei7o1oQOzEmMMdL!GDJ8vHD1dF;bvi=I<thR+VV?E&ez?L?5{6H?<P&5nL~<-v$SXI=TS%rw2LQtmuFdR?us*"
    b"B_L<qqJpC^+!Q~47LOmj$0Ji+R)u0<qou{;An%--LF*d=#CEy2^tyLZSDF$BV(e=o&myI5)E7HT7L&Ux&b_0#se*<|%!)r@BH4?w"
    b"OM8jOLCK)5LodYvyg<$_Ls1~RZiHPcLf_iPSR}}yT@{=noV5d1G4Ht-wn?k0kkVfI1gG%%NH1~bc^GJk3->2-&P3h)S&Ya(nz-z{"
    b"?@L(xqxZXvznd-h_i<Ex6-nY;#D}+tD&9GA;w%AEuHUsg?duD@b$egKOtXEx-E7sa+Fx2t9jHl{G8U&h{lk;$L`N(}>Ap0<q$KM?"
    b"?EB%D=9<E!FLiWb&vz~0Y{<jI3WtRrd4$MDb~LO9t$D;j0)4tRGFWrz@ys?TfqA4D4=g4CF~$+(^Ln2D?3Lm^Qtoav9;_B*R&!19"
    b"ntKW<Wjd7w#fzd-9V=pv4L@8tA7Q)2A7yb-FSmzgC9-vY^NBP6?+EG<=f?WfURgiv#TvgtJ??i$d1Pf6kVK^)<4Ut}1ygL2At`aD"
    b"jy9q^iOy7<EIm~IaYuRK(Smzq;_SgEF{OPnTvTN`-(1==W5w~bm*^;<*BW>2k1hS`=2O%$+;aNt(6B|aXF<yGN1oOiSA*_LwV=!V"
    b"H1XBe^O2*=B-*kVAb+jP6sPbM4a9%^L}WDY9xzgI8m5bbL60SL+rTco(BUWytRI)UIP)6m%i-+1E)KT@yHaeF`)W@)t5ReG)420l"
    b"Uki_-1)>{Y{l{JPMTa`39MDImuOgFd+zG5;j?#F-4A<kdh`NuhUK_)%Tfem$_xL#e2w1LKfiuo7co^5G2HY(-apt8p_MS%gSx9;$"
    b"`jT!<I|&icrJQmHNiqgal&}|1s}Cq2Ov3A(XnW_`=yD4qTJU9+z=oA1q^)k_R%>|i1?~1*4Lv+FxW8#4_h=V0JpG0AxY5aM^?|d@"
    b"MdTkfm&4zcVnvZw6dFSB;X=NG5?Zg>Zl($P!U;Ju7mnHfhGO5se1f4|^v~N$=tL@zOtb~vcmprGXYp>jEe_XDdnqTqWTki?hUVtU"
    b"l59;IPOYUle{Y(o1SRlRgC%=53s~Dt1Ruo?3$5><Na9ekT5UE9#lrHL4937_wR4<l?YDN<i`x;mm`soZXJpdX_w5ELRe1J4dorFm"
    b"KS+jxaODu`-$uX3SH)BXUi0qbez$hb9^(8Adi9D{$gjwKj`z!mCfw)ER=<65t>eJN+{7G<2hYNZoTE>DDJ#A+HHyb4kp*l@L>BpK"
    b"=&a)MSZ%GP^2!Brj#1z4Mx%eThC-AZ%<O>z^e?n@4B($Dt<h`b#FY!~6*itWVeq9583(8V9YnOzX1-L~F*ZQBi?#F|!5IXC=>x&I"
    b"7Dsd+TN{)~LNqE!3QE{xPctDTqIN|m*ucq<0CilpG!PnsDllR}ww4nmCBEVTZ=zf4_Y<7s3SYBxta#VzmK&|Yablk&NX!KZlKf);"
    b"LGHy8(5it4>*$0Ny1a%4;KhSUDm$n*ce&AxM6+kDsCBG5<Aj)j>A%_r<ZkqNrIY?Cl$lwBEK`{PBRe&>Tqvm4Nn+)AeJ;I|Xt|jf"
    b"vP}S<bWFZ=(QDs*)*F{Cj7g$B5rq7Hy8)6$;}TGTJ7h2;yLaOV%&>d$2hSXD5pw?08iP}1V4@9so}2~@O~)Bq17W!9VdotSGB>^d"
    b"o`&d~6ch&tV6CBhvc#>>WFRLO`Cv>vSzs_fgVb&cWQ!=1F<N?kzvMCpQO{-}Z_@LOB$O0@!Sj=<NYoW~pdHhN%Z;@GEQIM9GTa=K"
    b"l1NOoGRGL57jeyz%d(YgzmQYN??(b1GH-@k{>b}{yxk8dUwbaw$oQ)UO;l*7!*r=Bx3gcP0*7M;j~CpK1O0FX{K!<2!_jFpU5F9W"
    b"<G)J85h_2`m&og+9^j$rilrcwe<<wT?I0?Xsk?VX<O@@h?W$WI=G*n~^cv4{@fbuLLo?R+X-2&gUe2<++a5T}Zuz5K{8F~gq!t@S"
    b"6N5~YJGds}5)-YC&X`p3jEOV<qpYgo1{J)z7K78mG$sKLW8K@9<FJkw%F)FyO12aN@PRrz<1PiN&~`Ml*6W$N*~E-g!nl!15`34x"
    b"%3I71)*Ja6C|As^CSru#n45E4cFNjkHK9u3|8b}c9@DtoE5+teO|U$H_dm%utC2-_Wx{5^XRF{gf_sD{m8zfiB*)xw8IssGtD%h)"
    b"@AAVvv#RW$F;_~-wOjQs<+SF~SJh8$ag)GV!>S2f-kc!}cWb0y)RnxPVFz7F6}J}(h0R=y6b3~yo{}|}b4T*M7(R8TzHyR7%<v`U"
    b"B_-pOWA@k+FvC|+WGLbX)p^SCo8gpqm}`e(tffow1w{vmO=@jxc&LCW%IG-KXQEef3y;T`(gT&Udk#vP2}fWGE0S4llH%Tn2^kEH"
    b"HHfe6Vk6C-#%SnFOR2Vdb(PZSaw-kQWZIUw#o7>+rx|*DjR-aYsmwrSXn-$kPFaNTUL+Yx<W8?&J$ipvyU_1zy*pJ&$`|toXfhj^"
    b"+hj@&mvCPZ$>Ny`^zMYxt--GF<|I!S;Fj`yj{6z}SjQCEc3xvDZ>k#6BH73y9Ae?!4A0S{U#;R_(Ya5Qi!Hp1%O|WlGvgh?0P%4|"
    b"iHPdIpqsWED?{$8;^u>AbA2Z4;1o8I;T1x`YaCkWPykLas0KT7qn%~8qd<})sBcr2FFL^w1?<sF?_vz!+offTV2bcN3Z&Cb^f`}8"
    b"NCaFg6<fiLP>Ddh$ao(I64|b}so9XyxhH^`C&E{5%qgd&daFv1NV$F>*I`mUm}@tM7o3|p$IAgOPBD-($ke$q#kWiZrnKZTw?M*i"
    b"T$~t~Af5N$@};np6O6(mj9?%Y>MKsbTTa?*6KAn`+mmjYbbfn0^jZEAB7ynt>Y@x(F9xd1EV{d@%Q8^CY{Z9mx#`aTk<6ztO>XKe"
    b"zpb47k@hD(hc|gY3_Kk>K@dd{f|v^sqaY|C1Vbauzl!*)Q2Hb7Pr43o#vb7W;}?oUodTOYYI76U0aV3?PH{IP9-HPj%Mq)|eSvVk"
    b"k1sVFTYC8r0&ft6mqE=Pz;Z^hF!h_kHT7+6OppgV_RRG0^*}k^<8<8Pyw<&_-(Yc$`C5{NATop~;BpnHj#8#qGhp$=Fg|ZH^I^lE"
    b"VpAk@^x3^=t#{iud5tot^!00W2sqJ_A}DiaKc&+2uGhym$AQFLni8B2%-n(vd9?vX{sck_<)gtwH>M-fLeR<wp?|WlebJL{(qxYp"
    b"qrcg^cPCLf!I{4%6EMgO3^L=jPYbt@FXz({nPh^QDLI2^mAp`+dp}NvxoK8rFJ+|4w52a%AtXJD>~maHT(*g?#Ds*P_GXjY;aT)9"
    b"O$cX<i`jg_{sroe=H?Ozx2(W`nbPn|Fx*20B;QTd6-R8k!Q0&^p9_}sn|VetxgUg{6%mB(-`nw@o!fgEDRYdm>=z)a^3#7+wUcsQ"
    b"n>(B(4gkQtGlOxmE4=%TOgPa~$gL+ZyCTfdD4!+>LVltCiwSrU60Y5Q3A|e_Ntg9q!S#z)bNwGpx-MJDOlV+wtI3;(m)6pxs1MF<"
    b"N#Za_RnjIB*hEP@;9HwRy{i}9FECr5?ghWb#-V#GFB=iM9%PW7*v9E`Lv5(h($TngVG?N(covF$!+o%m{MU#$EcbNrkbtZ<VIm@q"
    b"i01*%rQ8ro5rT#GMNnl}B}w^QIQ)D+>qdqJK?pHHuZ}NVDAqu!#Kq^m*m~im>V?;1+ywat@@0NwbF~U2@%V-1Kp7~D<3}wFWW8?V"
    b"`c6M@x32K|&C9-U&lLGU#A#PH%&7g-<N6@Q43Pa6Q)-C(?j{Rgqurg<GR3d{6CuxOJ4hO@Uw;QR(ihi>iZ=(6iERPZ+sxX|1igFE"
    b"w46i{*NvD>1#ac_GK+enR~*RQ&J{~KER^RTrXN;aiEr8AkQCitq-#^4jSye(R=6$}hUe|hndscg)nZvMoSf>F;+r%FDfw?*1dLqp"
    b"6{@B@$G!%E@dEyoD&=kQr0mk32y8ai6h|zg`IN9|{7`5#aLv&MO%F0D=tyIF&w%8jQ5+>3T^Fc}QaThgOrTHGTW{s9Io&YMARA^x"
    b"cro7XVLNy{K#D9bCv=Ef33+GmEcroJfy&fCWW*DzGUlMb^e*x^abjVJ^uLbZWDAw!6YcUxTBFRy#c~$#255r{ZbM$-<2P@Pp>S4f"
    b"Qf`#V#&V`8NX=y~Rb%nYu=&E)l{-rUu4Uv|7MQ$XsAu4{do%-cEF8$vnm6BjoyjO*9Fx?d#KAW^Di?N1G7zZ^g?FTvTQe1cp2;gJ"
    b"K9#Oj6R9cSTWKF;*Crc>XC`#6t)FbB7u;3x_jF~NvN=lQEOrONH#^=WRCOALf+K0-ZDIBj$ESU=zFTJ+GdV%%Z-F$c#maJvH(P-w"
    b"Ltm9vn1-vRVjhc-xugn3-fAEF)ruy<5!d!IH?Y@h;Ms+fw5X#MftuWw5MrIebB)Es#hM=_SmxO)1JFg}v~(l<$kDfw3KhUswq7eR"
    b"&WKj<<HlIP3J@_CrPC8ada*2nDvITZE@=MPqn|<rj!)c(Hws};BH*yV-?eA)dsiO4u%zI3buLy?;jP+rCS$X8;w&OHkLy;}zSi%0"
    b"wMI+5jRM(8lt)xx)g{gX58}KF<7>c%T|U%<F<doS#yHjr{*82Th_fP;OGo%TLL+-!7lGW<K)#VK!P41Hb&L~UVnKN#)@v@%$m6a?"
    b"cDc@x+o13TBN0n%KKAMmS1<p`x-7WU2MjB6bZa<2Pe`s-Qu&01OI2BlO!uwmQkmeHo$oH+*oK0Qg^aQimXIYh0-&(9G~-J*G&LMy"
    b"DTR_j)Ci6!vXUl)HuhKO2#<Ux>J>X5M8l8@aRSkk8_}iM)_;}aXG};mnwWIZ)PQN)vr*V-BBbhz+dz|^V?;Uiy5hbU2LbY!y7HP8"
    b"K0c&&FZ&D*0Q<(nbF57wc<^#icuDUR;{@L<zSHA_aG-j6@I`wb@EPfGMge4HZ{xzFovNzHQr1jyfu}-AuJ=Y*F>>8Xs-fKW%E+;&"
    b"C`&|=Kp-Cg32dYvKn0$tD0bW0EJq}d!e|AMDm-ikVs%#`0qismjS;u|D)`~#lj3S#(RYkliYjDQ<|LzBi>mY*U3)&aY#n7^QyPxM"
    b"jgfrlOpStu?q=k#^1V<Ax8Z6cbO3*t>6b{6YnQ3E05Gi_>DE5N#(M2t14S8nVavS^9_EG@FL@ezde^}oOwhf#9!|x%Z|M4lWM1|B"
    b"fUmuer6Pq25^D*1JQdSHi77UInO&K<;T*N&mymzbW$NDbmg2E{t`Zb?CvTOIxDdpyc1U=j$l=~cy;tiT>i43SK9axC=Ou^<q0fpF"
    b"SusVCtE5VQ%c-HiRq?z}C-RTVkvw@Dw?Pe=X{4QEa!$^6#jd(!6Tv-wB?8Z!l+SRTObWN#1I9}w%lXKdouqWhJ*XXniUvcm*Q@6!"
    b"KBq>w;Zec?2n?kE-44y=S|OU49e)ptIM7)};ULKL6CpM)Oz48WM7FVm<q%O<dB~A<J*HCUjPf$!H+;M4d9EUf2)%+<S6Gbs>xc;="
    b"WhYnNImCb)jPQ7C)7YfDYRD}nI9C6SnDXf_GUeS}yVL5OQD%d}2?eZztW3W3iciU!E~U!2uA1_4D%l!d(8Iz(%#t|rEi5c|q@k*k"
    b"^j$kHwnsEG$FLRJ8-3DD^aiY+o4I#zk%J2-xFd&&(9K(+aZ%K*finMay_ymGPs$S@|6yt>%`b||3uhEu^>_^j<~P}gBrJ3kb^8ll"
    b"m*g_|43<mfa^>(E4~U+xN~+-L4v$4Q9Gei@M%(a0*)6&SW{AY1Uw>su^i>ki<~+eRQwX>INS+rgcm4WnUP?~HuRY+a)%-3o%(vmC"
    b"nFL;`S0~924OPfrqb;7|#oT`&1u&S$OyY>D;n~|!0tK;`SXcHL-^OlM;<lL%%V7t|T0x%jQh`T`V0e+}W0Yzf{&=hgPuqi6bcS!|"
    b"jAE#Yj3%G`LS9`OdUeS~h9|2z!9f)s!xWHNPgnM4GSx<wF<ID{fIF~>6J`UhV*8d;M4h96TQkgP)m>H*<wL8CFXIBbjJ(FkzhES4"
    b"@^t4Gh`;S-HIHFVULeyHO_<IaR^dF<-helHwva{j=4LKaeIiotFuB=T*jd88CT0)mW1Y-;n{X*TqC(W1tJsOSj58KHC*^nV3MYsn"
    b"={bH<&d_CucfVmAGc5iktfd2h7S!cI9w8|0f*wEa26@wOo}rT<xdC$MNt&G_fKTPKS@^po_Yq-}pdBo@JC+X>7>i{nx;tP%G#5lU"
    b"7JEmqV&m}3TLSR#fT@UN6u(en2F4Zp{h==yVk1KiH{=%fmeGUWsn8g&WiJ9QjCdjFhVNjFzs&(R<8Pkbn)j6W`>On&pAU$QZ(ltX"
    b"AI$}o*WXg9m}TW_BJKinUqMNNP$7eTCKRPKh5&uI2$3P(<C5Q&hMa?BJPuDQydA}h30Nh=Ed-1<UgzvMn(!=Y=)dT?u*x4R^#{AD"
    b"CL-=HTCZ1>O=A+cjM0VbAc7NO$;4b^gHpeTuX_-v*nwc=FVWWKxBu*tL*nV~(aVad3LX*Q#hHU*XeL;nEQkQFXMOl<ROwx>$qXUM"
    b"%@+?@G(o@DWC0}GQa+zPfj{}w1GR<u08_6bF0yi)QrAS{hzIH7C{l95&#omAHA_*366MMZcAY~9b>H>#f%uXT?0Ymp7?R(H_NO&q"
    b"_Y*7A3A-A#7t?{PvU=1vr6M!Aeg2w?etD<f%YI+)x9$$rBl~I~!kO<9V{0*@U<24Ci_(9b&TO2wN&~V~DVr^nm90bbC82mr+l;tx"
    b"H;>x@z#QCTiwEzqMNr{F5}>MDiPmD|K0I$M9REBeMn`SzBgg%0Q(R0Q_Nt+~U<J(Yw30|C6>oVGhY6}N{U;b{?6sbv`&|MCyP7&m"
    b"xQiQcFmc|pFCe>okOv5*V+8GKkAM*=+wHmMP078;H|d6We?+mL<o$uTjKd@gtdZeW0o)X{1yb0Ro+IG;Sq^&$>+@0Z|F4-KXuj+Y"
    b"uVc!2ycp(Cw%Bdo=!G-siz>59(K##o)+QD2Csz#|Y}RXZSHg74LFPv79AI99a^;ZOX;0`hjU>doU<?Hpa+&W<NpBGdIu&voMnmLF"
    b"WaRs2=y>_3X$@VyrDyMc%c@H(2c1^=r@wvOy}t__OU2A~_{7o2B;#yeOcnVv>7+R38?<H06q-?v$VpOSI-D!=m&Zuo8SIF3xiKC1"
    b"g^9yFkT}dgMI7M(tZ1g_6*-t8`dA#)&#=S2P~ij2&1*kOo&QO((cScdqx<QZb;of4HN)`2r2Lmyrt*pBo*tni5n`MOUX|;zxjVge"
    b")oR@JFzv;mJnmeLUBv_tuqbQ_Go|=e5o?NhkkxSYTH}MGW_A2)2Zq!To(7An_hPe&c^Z>US>--RtLm?Eg_7UZB+5+*UdlA=RNC+4"
    b"l1e9(O<rD8<voeH&dG)39|<xx2Ox@04K1Ac(uL!ccM+IU@{fql1YbRq=k+gx+!_>qH4H_JAQZh4msX2CwL)p(*li25bcJ4#3-x}_"
    b"EG4O&sK`DIfHC3dd8QmF@uP@lh`6wtQdm4oCsv!q0uzg?FU7McUo+O1eWk^-bb`cIksB>g0-i+8j8z=sU>Jewt)gn?H23hyckgJt"
    b"ypuq^en(r*=+K5JON|r>_*yV%?H}LI9<y$Ch7{4}_w*xDrxHsDgg<wZsXwBIjjR!dt)|DrKrZ@?s|n3&03Gz{TT)nt9_TyHih05*"
    b"j7zO29*LR>$t7V?G@Iz-(75SzYS&H4C^-pf1n6X8-xw=c65GU?k|V=slLz$Rx=JPtXJ}aopfYobw;v>;95(T+SwKp@03K?i7>DOq"
    b"C>f37Y3R$Dp#(3+UV67gU)g}WrPn{*-v)ZEy;{>*<w;pH9E~$x@$VNp8eR0pWv!?8ZrE`IO2J-BJ^roce(Fb)FY`AO<5PXSIL#eb"
    b"y18QR%~7phE04RUN4fb^t<{`Xa*L;O>+*@7-Qd6SSsk00RJ!#^t=7$9{pN8lm#a0m^V{$5=iOQ}_jEje^Y~@a%$2@%ess2Pnoq;-"
    b"#bx<(_u|X^%eNns%4O}T)2#gHR+{rK#p`e5;&pER(XJdH4J)6P-)obbW;yrxZ2~<sn%_>3x|4F_qPab~s85fu-!GH;{0sg!sSPf+"
    b">(k<!b<XTOl?NA3<<CFLwejNkh=$s&eC|TO<8M!&0p`!LKDPzGp~yw;$59i<QmZ|E?jBD%RPPi3WNf{^805ZKxA3i*%azKNiyDuA"
    b"{0L)KKh0XL)2x@xrucoabq2M%Gw2>Wx%t+qHJjz;<+s`x-f!ohpDsE-ps9NC$Mv>&18~bm5U7hL0rzwP9d+<40a%}RyOqk92^D+F"
    b"!5;u#g2|um6aCYXFw`2@2>*ZiWBz7+db3?T)vzwW3Uy%;E^6gwXIrjae(N-wlg^LJN$qm-<LJl56HHUR`~!*}!DQk4AKh=Y&&>(8"
    b"4-Nk4<nTSz{XzBN)#VSWPyH+K(eL`?>2rt1!*CL;^t(gjL;Tgbf3wpxOY75%ajgk`Qkze;?sooV0e>Fh>%{;Xt|P6%oFgT`q<4=k"
    b"<8o?$ek|827j@gbm|D3>?dXdGb9wQ(QUgk)wmMHWlg3|rG6{b1_2$cba5;6pY(Cd=^Dh<<%cN3k0(lLNa+}kOT4!+a14!-I`CPlX"
    b"_yM!~#kr|9pP*a?YF29XZMoFp@gL8>IAef|@KfJDl?gu+>Szt)&S5$H4`|L5-=Y0YZVluN?QiE#W$I&6FC$IS`|k0)GqpNf7@tYR"
    b"Tc4OP!GzWeK;9)i`h0Oov`lTZx|Les^BL!2<ZLTVD%TtW_9{SN6P({CgtLb4e{{xxBAovxz?n(31&za>LGxRg=lL_%$5mJyQ2hzf"
    b"RITaa6sEMvIGxM))M$-x>fro0Y3#IEFNs$`|A5m=nCCUThvARm>1e|Je_0HMSoEm2Ek9int$)6THepTO)-DH(N2E7ui|EVAJ)VBr"
    b"V*L)x*9ES*Cc{tfo0Tuk#%Ef{^{1!K4U!d*Eew_TMGY22vo^$qArV-Dap#=D#h^I>rckfk0Dm0gcZGkB>&;KO$8!0mR=d5q{K4-p"
    b"t=6>NZy_$t?vF~YOSrDwewaSpb!)(s`gyZaFSp_0EtH$KnI|>c(<fM4z=)=kcDGhT1Q;KB<@a4=k5Kf(^!umxwA4S(uKVQ{&foj#"
    b"Q>*@jOsib4^~yma`11b4@8d?j(gvU>?GKHKeT(b0U2ol%VaT<`MQzgRPN1)P%l`d+rQNl^*P0E0YW3WM4$O9~ovSyYey!bV)S+Un"
    b"U2D<!%qdL8xJ})(aD7c`x2;CE4C9B9fUYxvcdgo_+;4t6YT)==(^l>~I#X?Hw~gk}ht{nEX?^njLivf+0lqRfgP+N5+j}kf-faW^"
    b"?@roBP~rBXc3Tm3Z5)?){~d7-w1yz@dqBel{KogK`fa~EMf$+~?v{wI3+>dKM07ab-#<u_s8{G)3t_9-&~L2`ZGA=<YS^FEws5ZC"
    b"5B7z$-g;lZ?bM;|8sHSV{ebUrOz<xv1=~k#nOMKxxV^swSh`fbeZ>9W-k&$i_b^$l+P8KCslGkE#d`Su27tbAeJdkT;<J9+Y9lJ3"
    b"&2k^s{Vl@Lz`6+E1jb_71b?H6d>qH$zQ2G@u)cr``lrz%F0Av~Bwzc6bTw(;Or9F}zRi6>@fuS)P7TaIJUN0t*gkbZ?M&LO4|SS9"
    b"z$3R0q<AmJ*8n<)y`u*Fw`{#9MBYN<x9xLo|3bh7^i{h(ueWKgx|3TuS4Y$i!`Gtku&AMpKEqY}em({K)o)usU-$3~E7rO&Pw=0>"
    b"FW?`)H>rM2*<}0g#g~i5?dMwK=6kDtL-1e1R9#LcxhaB<7`{TX8X~|jM@O~G=h_7JS{M#21!LH2-92B`>Nnr9z<U6-_5AyK{l0?m"
    b"-L2o>d|tor+|v5{(Eo_+r}g~l8$iDRR?>kr(`yXA1N}VTPj3l#xD;_-5VX7ZMrZo|q;)x|=jWHrN~;UJpk;kuUY74$Fu#`<AFR)f"
    b"t9%>VUji=x9N<!u^atqpUY;+9eZb%4`>VdQe8Tm6ZvuWV0aZ8cyVj;%gYg4@Y9Ur(s+-f!8u$lvT6_O{@B91it<y&S)9#hq^?JG1"
    b"x@+9duZDp1+PCxfNEY}t>QnvOi_{CBG>Zv_6j?VrI4KLcK2qvUy)YcdT&>AZ$5$YQhqJ|exdMtd9a2`d6%9LhTG@*UmY;w)kC~-="
    b"W@d%)nCRL(GiT3q{y~a39c)s%3Paw)yE37WxLA0B!H1ZF3oBgS^zWcCHMTbEUR;drOlHr^sT)iS4e&+9SeHzm{(E&^P@J}myj2Vz"
    b"%jG<cuJ6JQBi!tj3s2!)TFIl9k|Ck+JZM7+nR1|UdbC`bV++sh28r&;e=bVJJVsRh=c0Ig{GW@2+A-9~QhGuMQ?4bsqS|oC^8JbM"
    b"FN0kvPHV6kkMTA_do?$t7r%Qau9tlV`g*{5mYs+L7~!SG75GBeV*WM2`?~b!;GjS}ZhJV!EM$l}&saq-wpb{wJyUEzRpZ0EBo@aD"
    b"hzhA!rBpij6c6;dS$mt-Y`Tv`zC2F7I!(Q<ycX@c&nx0NbwqVh^~cMuJj0ZFiv?u_HHT@AfMT!Ow1l7hPEzS)!F@u`ClRi+6uLo8"
    b"01R}q)hjK+;S5d5)?(wg2-9u2ut??$55__;hYj^3;-H}Y*QFw5{2ab6oX~MHRu6YKRVRadkEo5Xm&7)Y$Q4i=X~{x`Eq6n4N}F<V"
    b"jhA1C@63A63%CU4vD9;@6vdrGKNxLWEFPy%^JE}Qdh|j`=L8C06}WRQ&VQmqh=)ofawW#4gmPSP!Woz6Jq)L>D@V!G%<wrC?KwiN"
    b"Z}+#39~<*D@kOI(w1-x=WUG%pO~nt#B@<TAWo{wHTgbyu(}hAM<tAG~hB&~}aP&HutT110Y^!AJQZPajvIB1XJmcbe&L0h*dH#;R"
    b"hi6ay0JzT>a-BzR`Ap&6z(CHT2|N-&1*zKu0L0H0iGK?~ZkZI1zK01h0?_SN0=gw<i4tCka1fyQfei(3i+i1XeuhPtKiWpPrHASe"
    b"Ykh#KXYl8!^wmui?p~)WHxS-9jzkr-Wzi1H87iy+Uc&9&<=X?9IP+0^&6_5thJVemNJJ$vN;n0(B<#SWmGR`f_(fiw=vpl4QZbu$"
    b"(oi~3Ut-UtjR}M3_&EE5!k{oc<J83L5ssRj$YCH1@*U1N*2siC-6A)Wxw+V+vYg)(cMt9{pDmVz%&^)l&;os?dABjS_Zf8Fe87Au"
    b"Ym2~#XG<HCHt@w1O`GpbLp%cD?!mQ47Rs4J?Ujp_48~6Tvt7_wvM-<;{bS*c-s;p_&1S2q*A@F<(w*+VwMcO$k@t=in}6ePFW1K3"
    b"{%uWPpqzdFh;If@4f?Hg12Qzes(mNT&8Sc9*2Tm&8g={TV)A6PruOZ{^s{kZw~dSG1T9Fz-%uTHfd+luGk?Rb>XlJvb^@Bk`<u({"
    b"(U)%@bHiHuxpt|Jrrx?NzbP$pn+mE;z1HpddEL1^Z`bZ8C!dDRr89O;KAFws?RX9UTDP^ES??&nt$lh^%h!yLzkmKvgL0)hD4^|="
    b")5Yn<$JzSH9M(R~7D_kY%frhb_0IYBOZ(eZckGOf?efc0XE8l0Ex(j+7Tcr3n~%NAtM>i)^HctOG47e4w{N~(w($4U`T4|dQn@LX"
    b"`*PVOkSgPK`()x9O?!G(YONb}&;p+(qtUnC_4%9eQDbs5TL74srvPnpIB&jxy6@cgF06Y0s!@0PcgJ`4wGZ}PXA2<JYfr=5@~5l0"
    b"38SsQZ(Rc2_3m1ArJIReJMRr!o6=yo{0L3{ZsWg~-TCl)55(fZ;N$)0r|IS8_wwkncKidB+E0y1Ta+^vSD!1B^Lp)O(R<o{dvkN&"
    b"nw)&TZ1!$0-#orqE8Tp1Dm^-He*0MaHU#CTbyt5HKS5JgeLTOeoeVFV@4NHfZR75^e_#99fw_7bcJ9Q#m#xjYRbE_9?}x+ZV&UV&"
    b"2HpOm+p6C_)m#0mj?zutDbJs+-<uu#cKPws^-X;;{no5?+WFz{&G-3E=W}UXY+Q5;Z*DC>T<3aY-~OndeyMfJ<NuevcYRV9X%hv%"
    b"&tFkHU%LDFo)#2uvoRksxubv}pfGWwLs3D&OO+SU^Uv?|Bx+%GzcaHDyB~I=E4qJG37OCRnxwdQRO^%%(e{=&YSUexx4qeZ2kosJ"
    b"wUTuZcWY>F)Z#5d28F9=V%XoMJL{eoq?;x?^CZk#MCw82Pa3)VrJ5(FRoDZ^)RLQXGt?}LB||VrS$MnUoT2K+mFT9DL~bidybWhH"
    b"G?Hv>NiQU_X(F|zT!c_hq$4prMRy_BG}AZ-YlDQDH*rajf-Wt$R8*m5&l;P#>MmlJj#|xO06L>4$edF-abz2(;#NabD0^#&0`vDa"
    b"P$7%Gx%PE%F8SS7JBcV6CubD4$1@OIS|*947mk(q`kia}BDt+)NwqSe071=L$za)#49BsEzq-=}tw(`Q$ZyjTbk4$xbHt%ypAPdI"
    b"U8v)eb19D8z+9=4kvNv0tu}7QP(UX;XJm*@W^Mb8n2Zl`qdXXzaR@i*!d8QV%x}_{tegy`hQ@ODM?G8J00b<xqiyeVaydE*;Z!CF"
    b"Uo&JOb3Ee9A_(j=E!u{8m>z?&ttPjXCW7CT#i^Bkb%U?t{1~*xjgCXN3oEX3<GZq2f?7}NWaH?HHa_?zLH`NjMhd^Zm}9Pa4wk`9"
    b"fau`dj@>fVPJZYuoAEd+R_*3)d>kaBWpp@ze}yVHn$PyKE!NPa9aAGB=pgYea*GscWGjQj*eYKkNp3SmQf+nMINKrd#dEOY4+hMa"
    b"rSd8Sdkj>Gr8cMXIC4v?JtziS3Bsn}FWK)J8qS~dLCf^`V&dUGO|WR-Z+X2~;cq>vemmY`31M|1>$iI@*+EYIW!!eRk$yWUB$bwy"
    b"sd{M`xMVVXNu?gsY68mr_)f2(sNX<0dH}|}yYsOxHr=T=X!_$rD91&Ft~xM_2)C@0xP*0S;wzi4Vc?llB*~DASRwA+sG-qh+t@T`"
    b"O;OI4i8D1o%`nxc89r?|?$fM*Jd)mx=e&sw{vqEL28yBbUE!nvNg0IC-Dt4x>l3#{X}GKFCIJSsVnN7mER}_bE+$b&_HT~4CqUVz"
    b"1saZhN$>j@V0a>$Bq~IOHq~b0uS@s2PJ(dh5Xl9y<ib=)u&o=kVrJ<5L=4a8rr>MkVtsb+rZRAbOZRRC1IO5QhQJX<W+Ic+SqIm0"
    b"Pc?b!_8P%Hf$-`d+ENS_Tj;}Cl1X3=cRCDw_lIuwvSJqQo!(3voE%dXndP__e4FKsL9WS1KQ1PDfC44H*3@sJ3tVjyhinZhlSm*U"
    b"(aj9fuVlzFSg1&$R;cHj!l8TIAPe!y)DdMpyr=yo3AsCj5L2aB0nGpefw|sPXi?2K2Wy2$R!}<PJzs-BTT`B>&0^o|r1CV++f#p2"
    b"M+2ZZuve<j7MU<r`l+d;%adAM22NkPwH3(mC>UwU=h1YgB%o%wh{*D2EABe+Xc#Q@V$4x=ap`m7fT2NcptxPzuE(^7K;4N<Sxzs;"
    b"THaJWdLklB-ELRwi&?B^<btla(q@a#SuzOsSWf8We%3pTRku)%(aj9`Mpr6NF`dIY$nuwDFn_BB*pdY<nU)2`B>`J<ek`%rk_YH9"
    b"o7bu4P1w9N7IB`ugn4}+VTbdiSuYva(a>T9OYFGQ=t7QX0c4+yOfXKpZGgZ)Cz`z8jrC~^{uGO5G0VvoLMGN{#Zq2{{Bj#BxNas("
    b"XrTs8Tnk*d@#Z(wnx&5FDS}U1VWUm2eIl1Dg=o`pD;&_MG&R};N1yGiS=bWsVaU0RMIzb>EyT8h4<7v38=Pj%%$eV5!zW?O)5xJ!"
    b"j{*{ex!m?ekhunx(u^czE1zSM^y57ktvEnXz|}^+h>1~3va^bd>#i-ry4}i$^bV!Us9Kj@V$xXj6}Mq8JL^KKp((*oAJmDRLOPxW"
    b"ODi3yaGGR%5>{=pv!;XM=B4Gj(2HJ92y!n&*%6DEV~q3GkX_qk^r`9PohQ0AD;=Vs6zaO^iuV+jg#2^r0;g)OBL{BJ*3Jd^Q6m=R"
    b"VhJ(M){MfwmoO%LoRfvEbR2!)_PRmBtphSKqciwX+OOcf6;S@{@SyUDRQCUh$~L32<DlB<=_IT*;L-zucGJSrI*z<mnm$SRWlr3-"
    b"Cb#1$A+vf7O~WC>t`~iUP<u)Xg(e$w0p1N^bPTDgLEW;|l$-0eBq-W^(PzoRNfy?*mG6_=TI)ySJygcq(RE!|OaW#xD7tT!2DNeq"
    b")N#dl29Z|cH!-EtXrQDfg(jffb{FE|<dxg4t_5L(xu8{m>StUaB++rpPshn%u_t8grG+Y$%b40HLE^jdTMgY`?@2Un4fcI6ZklT@"
    b"ncq9RkTjug+}?ZhtN;NGyED1HZfm`kkpWlhQrFJO(%SMZ>;Sw}SWlU2>WX{~zcw@n)cvro8#30_AnbQJHQ&nsk{7HgaurNsn()S+"
    b"tW~=owr=#)vJ-Bmk=4%5nxosgp)2>WD+OUpkBKfhgP3N`8L#!mn-kP`!RoCRu+Bp%_>3vx7+3rN5+q%W^HV|_lxvOcvm^2Sm}JdG"
    b"OY7*W+#cTvh4P}^Z_(a(7bQ}(-HzKw0L_2K#6A}iFI4kuXx2Sljl*WNP3&1z&=mz)+viY9OK?#ET$YU04%F0TGM>4>WeF9_Fk!`0"
    b"69q_kb$r9Vr~~GbNE<rXjm>O%!{0SDbC4|!*U9+2kxI^&Nk8N%HMO)ME;skqFiY0%wiv5{<8%wj(AME$MbGM(^rM`T)-Xt-<@PYv"
    b"md<3k83-B|_8aYkr9mFs)?3^LR22U57^OB?io6xCi;K+LlH-n9-4#H)0LI*s8u|VpeC>Ns$b#9l$+jnE+1zrWWFMrEPKB|i6cbnI"
    b"eQId@MEa`tH(9xy5y#L77w@TRnzTH4aXThfvCf)pZq}VnJ!NCkb=bH^11Kkil_C&JvkJQnag54>cWd6ibaq|(8e(b`h@wKdUN>kr"
    b"Q55|&nK%btl1nEis=bKQP%3j@$_nTxI^$bE5%1YSC*~b0AkmP`a=s(V&OS936J`#{INc_JN*zCPbzc!mTWQk0_{PmdBaxvTk`S71"
    b"sR^YYbWqbV8mH8=GQNQB_kh&J(CaA*IXTo#0{QDCPTY`}!j8o&XG7ilwp1=cDH9fav)3Ai{c$})D~9PAKyAJc$sx1vowG@-)8uXe"
    b";it|_A=b_US@UBdP`S)k=us9^$G_Y@bD+A_Y8>{%bFt_*J5XyU{S9rlfXnrcsAj!RBZUYda9!NOKB&=9K}Rzpj8!8s=d>e$pTrtf"
    b"fV;t5X3-+Cf^Em1ri5;2R~1hUZwDn0MDmanS8fXHH3F#C;dxgNoxSnClMp}=sLVxoShka!TWVhx<f3B6%^G3Rrp<d3qC{JQE~B4?"
    b"EP)%D>z4y#s+bos$h}dPhyJ~5OarsI2~w}VHFU}&pX<X^Ykh;MvqKijtxhBd)+uh6&`UZK$eP$xkjC8#A;?>IGE(^>)9<;ilOhy0"
    b"uC3aN?`;)*_9<r*FFreCq0_IMKo{yNC@VZdrW*C<l9M@-S%Pdej)hC9Wd~rm==IXqqUHIi1qH5tSNNEei^e_ALvjlRZ?F!>)E^t?"
    b"h*!e?T_L6+y;+*SBO^OF72?L}K`blCrBop=gSwrb9R!YKY+Y<Npl4s1-ud#Wx+^O=+ehd{KUMV@E9u>wbqF0O*h<|8$MaNn^%ME5"
    b"cWY9N)Kd3oD%dT7?aTBuy7tAUV3p7<8&C|9K6RlQrH*&)51ZZUI-9S&uG>wXWZ-`co~XF)o2605Ny)TXd^ICio-D}c!D%awPV|#b"
    b"-Axw+3PxOkgdVk7+?zVP4}Qf-g`%?iaNTQ8H>qpLhfEaRiu5{~iW;XxRQIM;$}aAwiHao{Bx?l<F;HNA*L7tIjbSQJMkMk5&s5@J"
    b"p5cy5Q;|u*kHJklPLpn39G8Yw7;;@VnP?${VD%}9rp;OGmjFs-ps1;2q)>0-LQcJv;(EOD=`|$RaiAK7szOlYtnVx0Fl#5A?-MrP"
    b"rj}qS#`|6;ofAp(`X0SIK;=quHx3E=%^87Ut`O|L7|4R$yEAMM8^&&&Ll{lh4q*Z5Cbxm4f$L;#nCD13uk^gO2$oal=8!>*3a}#("
    b"fl7?PkcdmHf%}bO`$hU5C%PR7{v4z@-PfqIx~FFsP<Sn=r8X&cakA_J356`0PTvtzw^*opp}lp|RHJi$YDFDeTMFWqKupm~uO#GC"
    b"VbnV#D6VEDk+S9~qZGS4xqz}7+FMBNTX`&#L!qX`&b7#&Q`ZNxJ(De2%k^5I#}mg&K9#%I5`Ado9B0UOk`mlW+Ke3IBz&eyHUPnR"
    b"bVbaaH#OXrX%FcAh@_<r$)7ZG*8jAiKQanODz`CM=%kKje8{uZkMF!5ikaZZiE2tvO<Iv2C}ZEhmC~1Jok(hh3N-0{K?<4A22&Z;"
    b"?U3=(7VvuDkS2G}+F;~hc~CzDX2%NZ?nxj*ul+HAaL6F*WxOx53daGnm=H<uY>F0k!{1<$J}J*OMDp&`nYhS}_34*Fpy}D%OLcEP"
    b"^xdrtWr^rd-u&j%mQq5t$r&wexs?YYxkA4}9b#utT}sjyIS3<;jQk$Sz^F?!+F&bRW5@I^-ZJ*bS;G%1V}@W|D$3Baz2(BM_nxvp"
    b"b!}m+xY&KU#QuaS)F(D@mq-Wsp7aCe4<_jjHm=`0ppM|a<=M=SG|x_5=8{>b5}==mZq`d-UfpjzV%QIXfG0#|cc`H2iEFNtaWk&j"
    b"(Uq(L%{WAZGYT>yM$c23AbC$k(o7k-zGNM+Os6U4Dl?aNOVfohN1)m6(~IKXdF6VTZfR2{3op-*i-d&K)yE3dQJ;nG%cGOAG@*7N"
    b"+0>&0qDmpO5U#}yND~A(Yk;7A+F{#AX$_4D7Buz)!*mQk%cYwOUMv^0L_(u>hRVg0J77VIRI2SPCt@(h{G?KHc=(UAaP*U~yOUfi"
    b"ss@vwzfovLYG{mttmvny^r1zH4k2MXPok+E9MRewm{D)(6<u&a$<Wj|hln>a8tPuwCq$7G-|>!M&q?2JLw}^D#P=*0ly`j7%@T}x"
    b"e9|w4#Wj*_3T2}&gCKafL_stZ+OX$Ps)4K>mBlcyG>**N@d2eU>sWh3PI77Ukb)yI7dQCpPOfhaVV0|>wnII&4I3Ah!iGbI_#wOA"
    b"Ytr$_W2wu7uq)Hob#eR!2|vpS%SS&g4W{Uha_!5Fv+v5gV)!XD(Beo0&=*Vw)R|NuPmm?m#<4;@uc0R6FCYcVjg6xl)p`=Bb-%&v"
    b"C&_dH)O_Z$Yn;R<cbg(n)X|~hE-Pk)Bnt-eSaGvUo$u`V)m{B}v*)NAvFtc}Bx>T%JsJ~*fg%gB*Oab@D%X3<wKM(}7`-0u4?)8G"
    b"=k<DoZi?4^@-EYtAl1hDKNTc`L_z9}MOB83-^!C3nm%c)4hMhY4h@oI6&FuxOhlzOV&Bz{5j5vehU^NmkaeNE=M8AJ26L&rLHBl;"
    b"AZi>dx84dm15u$+Q`b%4GP#$~=WnqizO9;OG2_XXHRGY=TP}SO8$YQG6_cL@kPbLje#}h@RVc+WV+kRanyOV9yP|BoMpV*DM|IsW"
    b"_0ucYH3(RWh~wlyQ`uRF`Uw*E6rZ8FXE(BEt|KkCRgzG!tcVCL-HF_Ua)Tpct`ICoAfFgM)TVI1h9-cX&~;?2Ok^SjN(WNB>pH~r"
    b"XUaHa6^iH@2IK)hC2@;S_$jnnSXGK?GWnFT96|GFcvH!pv+^XNmJIV|@>?x{UOh>ZsXu_epJl~@xC1M+f(|B!HIWaYV!>Ep;}wxZ"
    b"ASLh-r0>wVN@GM(jX|#&pa@vlt%ptm-C4u|it3h5raYoZ5oAD=L#Qf<f{lG>1rdegP)N)LqWDA<)i|Lca^YvhWht&6p%WLmsBR_1"
    b"KO+hkpBOF>h1@~G!I%k-31lKudl5YS3%Qk``W!&+=P6d54s#B6y&lsXZE$K;6@04ZSg=yNgLN8oYhXdF{ALC2;D|fC{e{VlK89kq"
    b"D)04243w_Is40Lmu=}UOpJH0CLD!9MFBV_k-4NG<gF%?<L8Zf@0R_u!(B^=bU3zjh#pY99dn<1_gB~~W=+hG2Nw1zg8=fk<4z#PD"
    b"JaKjCs54^WgWlz0|ER;LD=$k8T(eD$0(9WWcggYx1b2M#Gcpq|?XNx3kK5$)6OzbjS#}^_N&dZFK<P1VZA)cuU2go<v8S5OpcuBx"
    b"envB4-L_ieZCZ!}SDZuc=b)@_9g;!3Crh<S{Mpi)=KF-3@B6N;mDj$v?8Rd>UKwr?)GaL(t}V!d3Yl-(=e{E&=<(g=(}EcE6>()c"
    b"UO=pxn$X5c+g-!!LSk309LI0`*m76nGH(ij>r5@V4bfn*Yi7l|E;O>mE$UGoMYfU#yyAX-2J<O|&v15J@FMYsxfT{s0^7k}Or~DS"
    b"Ek~cnmFcwd+(jK$^ODI$$unW5Y{sp&?#i2+_*r*P>ig<#vrsYn^&uu<KIs}(o;r_e)Sp4hgDM?29$Cw@fN<LUVnx!Dn3x>82dvMa"
    b">A<e7@pX(!R$KG+m=@tB;<}+FTZP;xu<>hbaYsr`&!3Xp55Zs7S@UkT1wvHXoGw~n-%EwX{B)l{0b;6ygmjC;Zj?F`T7ph6xpbjf"
    b"dC#7N3S-TJz8`zb?Vtf2vc+3a=?sLJsIl#J9AAXGct)tMwL;DtK=2pimDdUVs+H=fqaDuk{VL!zkSp~qdqP1PmTiuL?4bzKf)Wea"
    b"HFn194km|UIfLu7ssn)QW^+}$zQ^l6ULQ7>P=n{Vn_hB4BY%(3v>;wOjkPgmL9rPhvZVn<lqPgW`{p5MH8H*QuyVQbb3=*4y@744"
    b"UXc=ISiXm2tt>=i)6up}XAbI2tZzcLEbwkrGiinePH~Bfxt$ll!a6-pHZayD*o5HqF@LK19D0E=V=%>VszcZ$IPMJ~#)YKOYe1z-"
    b"73HlKkgoTm#q*Brx~pcf7+7fp)Y9qKRWKUEhoxCrI|zu2mMD$6$dsWG?%;f>U($`UKQ>)Yq*!xHJ(}3fq%ExT8k&KwC?<kZn`1Ou"
    b"Dg_MG9SU2!LScg-7|46S#X14x>Rxqk4&$nSs~Sb(9V3-Bh;mD?>b1aeu*7F->JoZJceV~scj))^5RI~#8rY4Uq%w*jI!xqNxu@V)"
    b"*EZ-PC1|{eQo6Pa+-6;JP<xX>0c8j@mxn@nd*X2zYdLYC^Nm&gFhfg9oXndzBSR*Bz&2X8{VQvgbaYL-DKi~<m9EN>q6`*OBjTWG"
    b"7h)}*EW{J<@nkc4ivlO8yL6>`kVWi0E!sIoW|z-J%BhkpL>dvs0WIh@UHRh1S#Nj!bwk8}<OHRKc}8uvlWeZgi#^S+1$7q&(IHRO"
    b"{YJ)02A{45%6&0#Whjmg4tZ`5DfR6k(;>J$l(c)vCS5g?ZPR9_giJ>j6DUK__@MxXib%TljmFzPbjw#76zi|Xv!hN3sCC^T596e;"
    b"1UI{4G-@bt!B|UXQCC51UhjSop?Qo2fhF=i3Uon4tXk_;r_``m0gKh-X{fl3JPR8`-1-g&iP(->x`@eP-x?3jC8RP4OtfKaHzb}|"
    b"0tlLx66wxld{hJ(J1+2e)>zK*P(YoVMy%=7QXrCSzph?!pKs7OCy>Y5gXTd*wTkMve=dZjE17bd=n);QG)U;7Q`k9x^p<01yoxSi"
    b"QGBDo4a^#v_RYR@#)NlU)-f$UL#Ne}#^HHO^?2y}^E-_lafXjpxg{qHfkq@?FPU`n)qor{yPXy~*~zB2ys!ICI5<YeR)WS-7WB8L"
    b"xM=~!lI|s&xFH?;URgaG%auWNV%+IBsV!ZaNpH~oehlu~vl1+ClEmT}1!tsE$Y&b<hWzD4WlVPFxUL&8#`rmP=m(u$XDcCf(XE;)"
    b"*v)yutz;7IwWPadI)JvAkpLhWX;7w2+{Yu<gB{z@S+GMiH8lIjF%h%y6rypyjweytU;x+|98J|BQ5vPD>K^uryRcN=F^(AX(p7$S"
    b"MznwC;xV2Xq&MeI*Wg!}B)HX7hK{_x1N9ZR!b0@YWbqkJA-A9AM(I!QLDLsc&Gnvaa_z(~0<z0<NW@Cl8_zn0adiwTPzNG(N%lWU"
    b"N)KO*q#Bwx>J-|-4H2U{%i+<Cs0{UCK19^+*%x2s2uF(Lc-NF-ErqC|mcjv0LN*oF+GeNhaNb)?n~zHWxl}6RRlX<v<*e6GcEU7f"
    b"T^BuEpyZ3q?xJrMD|~3b&^D>5DNvTA{nap>Mo21fab^3@jAV^o>YMji3UceKFkPfk;j=SL8;EITaX((WpXw6?J>0)RSoG`j00Lry"
    b"4Anfw!WRTO9gs}@^k^~@ge0nW1UOX)nPB)jS98OhrjC}TOaL=i0hyO|R0`dv;8*!)Nd5^a`CF+zRopLodQ9kpx=7vDs58}x<Z@84"
    b"_^VsGvyOuzT1LV_lZ&O+9(}TtTWMJ;P#Q{jC_t05A?<z6wz74sbMr0Br7HXJ#IY1wh`7`c<*Ar9po10)t*Z}79?NbAs!P|Od#N+E"
    b"Z;Qd!C!zSQo8C7!5?$8N%;edz)k&qjyryRX54Ns=s`agmn>n6Tv3RIlTIOs}9N2EVadOm~jyq2wb=7=FxNzFPRENlXBB-b1Ds~_n"
    b"V}7ck@nVO7i{a^q4Sz4TM<ebR8M(PbL-sL`C<?ghLMG=@lFOw}q$PepuA6(1C9#&~6m<;w1$5yi*=piK4MF-5zJa@L(5XY_#onLF"
    b"?L|vs&zR|U(D%jh!KW_N#*iI(%U4v3gH}o!1{tEV^BkXVcD-)U<0Qv(4GFU6y#o$PoyiiVf?F1K-P}f^ae}O9uv!{-Eof)ze5Q83"
    b"!!lzw&37?`)zpn?(qHX*Ejt=Gg-82PJwuU1zHALTY>A)5l<+a!H>VvZ#WLotxGiMKE!NktZ02-_t~t|)V`-g6XRF%2ItRbvLj<wb"
    b"dOOqYI1z#f%7REicYO)VubirE-3-^Iuug9HGOnu!n>m75?g2#Hade4q#LNtM4nfS?1iT&E*n8UWMRxtRz8J??a@|-A%RTfxfP#bW"
    b"?J%BEKtZp#{x8lz^%!+&qrn7m!lQ1Vb11`OjqGgWSl|OJ?5vx(TR50c7sm*SuH&W8=69!4c5)>d%<|qP-z0pv>w$%m%iv8n^Z85{"
    b"x@}Y|OjUXtJK`aqY%Vd;JGaO6X%5$?=R!J0A&|7{Zns}Z^;F`gvy0woJ>~_te)gPK-?@b)$q3tASmMAEL2Z*uo|C?<^g7TeuKL?V"
    b"MFFiilJI-Ei1*jKsR;!{@B?W;1poI6+~YkXzt-a=JLj>$P)tX$MiXpUVrP8bE?Jk}hb}yf4abjkRr+$u$yfdQ(D4^KG5rn6m$54K"
    b"Y&9Oo1b(N!|Mv8L)hI?CsJo#_q=nPqXc3N&E6H`%eG%&Oli64#dF;B7^dTcR__3jlk8$X9EGR!!R?yjJ>3Xso5rm+?jjSLos%Ev`"
    b"ZS<t;ju<o5pL)x6Jnr?#b*Bf)2#V;_urWL2U@BhEf$QTeof=8L<Qt)n=is4RUkgb^N<g?7M^}wx)(H87ZI9@H)c5KNX<BmbRHffL"
    b"A9k-NUbCj5Fm6QX{4uySArW;r4NM4v)>Lbij}w5AL&eEKblJ%ZLF*l`tA`TksMM>bu(-CV9>6WFEq#GNASfN=h8Sk6woy0)<6sw}"
    b"xzO73&7CDf9J~s&S%MVS1G;CMHhsI{T$^n?LzmH}K5-j{7B;;4g8`y8lV+paO<RVx3;T^?*96A9l6!OL_#`U#=iw$uJW~*C=Y}71"
    b"=(YQg18n*@X58o1hCo3sjY8@yu7%vJAGd$XbUoPQ*PFSc1k|ZDM1lp`l4sB3V&|Y;>f0Iq?9eNyqcoI!J`EK2Xe(uGLiaJ-_X<)d"
    b"2{=ukyw!l0hBI!4pG7j#wMBz*Aqb(?zck6V5eIk{&LG-$Tda#-mt1@4u9^GGZTGTnEuf_yuoJU%D<vUG1XIBivN5#e^tx!i?KznE"
    b"5DMyZX{#iQMueX#H%v7q_B}mCgq_<p@I*!5TV6vd3qFiZF(cxA8RMBa6Drwp8_ee(;F-7P{6<E$1}#KA$qbq?HZlP#7YlnUHD?W>"
    b"eV3XlzAysJ;n3ic+e#tqD1EWjhcf79QC7$BM7GTlLgu!p39b!X;HO>sK#FR<?Qwe(kMcwei!GFkwuW8D@QR0JeM)q555~6DFEViD"
    b"Kn`2s=jJ7YlS#-qim98qgWK&!v!C=sMyl~xF9@6ZIgzGlZU~;sB{F+L1yoCYqT&vuniUg5Q+$v!_sEfuuqEAT3N_)i>yd)cu+fv~"
    b"XnBYAp0WwS_$`UMo9Z$FQb1Sru#D$;4Q#JO$;f01HQ*G~_{lk<RDv3Xj;=P@$AenTn6t)G!*jb@v+H$)n1C6qo9rYXa7CK~xmXmm"
    b"Wql5k<gEZm76YJ4B**cc;vw}<g0hxCU|R=|GM-IHJPQ?1BXbT#P~GHaQzVVz(a7)n8M|*Z1-Y0fkf7%E!<>ok4U$++ZlMMO)7*kt"
    b"TtDn5Y6VK)8kP)Hll9;W0*p-9IBP&RxI?a>JiUN!J6|}zMGJSkC*cY^%(@A%gUi--^A+mARX}$($&=%DGYp3y076w;E|UWalt55a"
    b"nejF+US7mB!(*uvrdzL*gkap$RwKf_2`Gs^{km>4+-%vI&N<n%Q-T%+R5HJT5?`L^Srf*pZPF41G;oM4gfbZGe2@+$Ly*a-nD~xl"
    b"s(Ate9xMrH2CNzzoOQhh+?b0`lqGEd)t4iaZPpB-WwvDsF4igH1O*_X+8a9*uoDVSCD0qY?<|_qy3@gNdhIJs2vD<W<Nef&PL%C@"
    b"<e#iI_=#Z$1|B~RXS0(q&53U3l$|X13Dccn;=3=Pm4@(HcrLbOG6A()O+L9fs9V*AN*3C5au%F=_5{#!smI=+h~==X%%DH+GnY(m"
    b"0VUK{z_Yg_6TN?15}Q4-m5c*03-uz2pvzz<V?$;peb7}OoWXG3o_9l#$D{EIA^LV?Gf-~j?R4uVzM9;Y7!7vBkx>_Hd%f8h9|qR~"
    b"QNet#By2B&-09e5sCuEfPr$hAJ19!CK{y}n{`92cfm&4{pNuXK)ZjOTBkl2pGvpRMP^%0z!TBpIrYro=lnnQQ%lAD87s`VUll7<#"
    b"pk)vk<PChB1hQ&1oOY8#wd-M#s3HZwxX~>*unuOU0qR469~f}(jOeJ{JlYeIs2-Q-H00l&sft^OS+eK}i2*TfLZO0H4`|GQ3bG_}"
    b"aRQ6Q-Ks`%8&VRQJABeXj{$&=Mer+?-l}k#HP@SF$DU!u!xwMoc|*Rp(^cD{o1r&oj2c-7TrL{3sT2f+A9189vmi892qe(35Hp8J"
    b"y&ZyC$jw-jZPTR95X~q7uF;Hw)RF5kEeHdA3b`JnW<cRq;NVzX4_4-suGvyqD0E0u=H7wSrzL9+sNREsUQ|O1jj0fn0{LgUB&R#n"
    b"1Yl1!G-v$uCHOTyJAGdY;m;WJv`Dv`#J97iuL0L0b-LhJSaxj6iYp2+(08)ta8~I?W~5~Uy<Vr0sVUO(k*Z2TlaAwd3PJuAv!Gu^"
    b"Dlsc&%_#<+33WH#z{RXdpesb<h17R~^@Fbrj9be&uvq=gZ%jN(4aO=!!cAa4#w3MBX4!+JOS585XbU4Tp8F+QSZ-PXO64=+MM+38"
    b"&<sK|#}^$LeT<2LLpEk60P1?MIm@JjFXFK+m9AK7t0!o%IDDGoWUmA*U{av#FEEP)xl9Nf_aQPfGoj5}Rs_sU-k(2ghohIp3~7@*"
    b"ECvG)_Dln`utF}OjBuemuW~;WzpEJ-?*w&;e!`sL_y|mAbm{W#vpsgRXm?tYal#k{e&In-_nGmovjQWrjhmU?z=@%L6O;}ECEhKI"
    b"kdrXsFeWO5Wz932UnOw%8J`*&mdhu93N$Rn>A5WGH;IC*FWe*02pmzkgSl}WmT!Qx1tks!o}rhdIs}>(CH7bpu0{PRB<;AwEZiAV"
    b"g*7oUjK)i*XuO*rs7)5BAG#dU_{O9_ZgUFrR}>OHg>VfO68Ml=FV(TEpce-OuxL4|W%CKt$Rq^gCNcyfb$}m@6dvJlVS}*}c7IXe"
    b"JFC#bswBb81d~QmSsap5*9|duiKA_&WY$IFERW+>#7WyES#;&jY>#Rm_%fdU!WgDG?C^%MO$mNlZ03-|8!8`l(}r3B&(YTn`gVsx"
    b"wQl!5P;OqHK|euRI~Xp3lw`&sDFsCG0j9nys~sqQUaJJNNH1~S8Qwk(<1d<kidKFhvS`3$y|O~OHo)Q<1D3jelCm)m!o&NSu0Se|"
    b"QxmXj)?=DNq^*-oyPz8lzo9M7q^)a7eawQJg{hn&I#2)`3iCE0W37r|F)@Yd-eKju$OObJHm#Zv5ei$q5bKtPSrQ!3Bc(}%@}M?%"
    b">@|Fni?7M*hu8@yY`@e6RHZj1Hbm~LaHq?NJem{@j7usD+^UUdRTCp_w~ck9-bR&)_5h6^X#`M<U1hx0XWvf6I>#~uYHW}_qK0s)"
    b"kAbx2HnG+XQ<%*vt{4|k5-wWJ5<gq_#tnW>3Ivv8?nd2|z;M{v&agizvFieXK)J3px3<D_6>6rNhrpOX3qfT9eQ?dV8rt=JflgCk"
    b"4V+Lq2uj803b`3S1Y#o>*bp{QS4})gzCLY-I!1@N3ucfMs5_|RWWhlJL$x`?XR3JE<E>5;&7_Z?d`)rb9hY7NXM~X!VpN>q^K1x2"
    b"?Ilz!xJ_P6%tIgj<oM`^@Z%GNv_TS;_p26%yBxH5^BY!oRo;A0npn|*G2@dgG*%T+k0@b}+S4tCi!AU=Y-aqrEK3AhVj`FjHFf;R"
    b"vCO2P+j|%4y86RT!Ka}By#hr6k?kj_Sr^28CHuer@i`}PIA!9BbT;uzQ<n{e$b+dH7&AZ1{Xh<Ee2ZaSXmTLL>fpAN`ibfB(MTk>"
    b"u`du`GxE4?Cgy}*;|;kn`1XlpGVcXkZd;;I;@i#eZLkDlZh~)HgLblsFMAO8+`S*x-P7YO&*ACB<08XTEY%5|(%Mun46NM~C%%vX"
    b"oAP-&a2GsyI$as?TSRkXFD9cuScY-^ff{jiViho7it+VpY^)?QaVP{UnMCjhQK49Nh>7D7j>Q7Ur@tDTIF>?OpS*1iK|WDUe7D{f"
    b"ZWZrik>J?<F=qFb@-?3SxbNV2oMv_1Kn)uK@n0%1Gc5No^%ND4F-doC<Dd7(Y#hJeCr;#4<F|a1!Y%4(aBH4&lxWTpmhNzz;Mk57"
    b";z%18KT0ekC>+xjI3$U|Aqhq_2YL#aZz+&TB}m5(75(@A#>ZO<by2ocxOGu<3R;-J)D2F(vat(ek@JCTNdbYFDU2l(#~j`#rH8un"
    b"i^u)PxQ+&HX-WpUp297O3xG<hV1w8RVEh>XsxFi|K*|(Qn*q%C6yQoULI5?}BWMhC^Z){uiWJ5J9R<31OVW<i$6G{CkP3Xih`b^A"
    b"?noTpbO4>L;l7Mxx`8o?@xFm$k&O!++c<`x0rPbnPhtGFJBU-MfVVa{)xfcM!0`#kBL?a?{>&P4uXh9kf_}Oajn7%b_Ik!R;~JXR"
    b"JC8S9<L-6O;~m$CJb{k0B(9-RDTHQ=#5Y=ovvaz-co>xA>SdEZoG$qu|8&Oh8R)M?gnsmPz6yVe9lHHoO%Lp)qtf@fVf9OwNP()>"
    b"*)7ux3w%?C^?Z#emQxy;H4}WPWJqrb851Lv-qARWy2ndPbv#A2O^TJIbI+GX(lsG5jYIYh=S2O)_gYTym6D7n`N0{GA!V&P`Z^kX"
    b"Q!|8hrK4kLQlZi#QbAgzK)#R&`6(sY^5k0`Js~5;#V3n^A@v+$6Nz!mNPmw42t#+0<Zer@U~Zl2h0+*!D=sRfByx`sff&v^7djOo"
    b">zKDX7w8j6dcA<^9w_6&WA?v(=K|j)o22H}Z@qJ&F)ji&C!|IJT+r;r1^ZWjd*_EN>p%r9zO}w}$d!<#yPP9R;G%=N7$@&sFv2DI"
    b"W=j+#kUZa>tLQ}4<ubwd(F%2;%@2^6ss7Ey^VPJnY=cDs7x*IJ${>lEkTCHwe0Q*vphb8P^uM{N>{$i~yy+QrG^h(tet-rpHq`#a"
    b"={8X;B4z;i#f4ajJrzaC6fC9-YB~usPkiX5%lI}_RG@bvLx<Fx!XI2DvhFzMU9SvUF2%|(@X=l3ec}sbfeRC&0swyJ0s^`y$~Vi4"
    b"geU1g-E)mxSOG4wiM&THROg)w%%{#41gL#$Q5gUWFjH<ZRY3uPC;3S8N&1^XGcK4BSrWRX*?L+OwEYJ%BeN+wtrpX90Z~DG=|Ut$"
    b"r7`$H0Se|le3%k=p86I#!7om@2+BQR9n9gSiz=`X^jfBiZ!RE|fcllb5)xL%5Ko6}NE$B%RBxg;e+canqqx_rj>+61L9*a*@641b"
    b"RBRgnEk3x=D+buOZEmT6ugjj@V{8+d)~56#<DB|KFDQLc!XXN#dP%SJ?H3_ep{Hx>&Jcjslu*6lZRoH)mZlOk0h!@7zZC#xP(!mq"
    b"fjnf9U_hP~0ejP~UEmwOnh+m;aKZlJz%7s8Qd}^Xo~M;dOODQ5x_-DOf!tkLlw5Ivkyh?h!bl!3%!j6#D4z;G%K<{kF(g_-mo$0m"
    b"B7D-x%qV^!f7gx3kx@dXhuM^=j>ESYuK=+6w5Z3o4B$U4v?v5MV^#%IE`)*^B@ZqNtU;d&ctgYD&qEiEz#{Ga5fvJQ%0wv?{va_f"
    b"z90r9r167`mo8Qk)a}WWv3K{}lNr;6l;FFiH$dQ%3%$k#Z{4GBUC@~WGby+<<05tpY@x`wcqu^nA+(>mVDXLV0wXQK9<(H%ItdDz"
    b"ur7>|8h`7;i(ByvKXEx?fcqt02texGXtL-M;7LZ14_$m)6nn+KwIvT-0AM~5Q5Q(`5)wXW1}-{JXQ-HE3W)2kvVwMdZFv<b5RVj&"
    b"Kxf%2z~`k4ITwig@Z>@wk9UTnE+D+dO8*&{;2H=L6cD4nY(Z>8xAoS0CQmL*79*?LqckBxucWy3%rzA0qf3G)jl@m}<v=~*UvN>S"
    b"I?Po+BQylt0-78J_mGKnfG(68xaC+pz57Wq1|}V?k&#hd_6dcAy+f4ZL2eMTg9OgP>pPl<^*S%VKuYFpD8BiHnmA9tcvzHfd^>|&"
    b"U}TuxeWp~%*7X`%LtXF~WoS+f2SfM?-~V0dB76CT>47<@`5MfDK}kp)qb_zRFx8iHjN4+NV1L6D@U!YH9=b?Sr96X4!7uNL41VE="
    b"03~uJK7n;35KzTMF|6qVxp-P476O`0T&VjJ{S8gU1#o}*wx~l*7c5CYC0fyg2bfS7F)J8!*(CA>{fs=r>q`N&UUDQ@YoU&9|3pM-"
    b"Fc23<B8vUW!bJIXUlMNcTW+M|5<Dxl8B%({re%fwj6TtzlW=gn$MNt-e<N~utH4|44W>#VjypJpB$*J-!32u0uov0Cj~^9!ZwL3`"
    b"S@@FKzmJ~~dUINqZ=Y0Rn+Ll1wEYKY`3V|Zg?G??>{g)ZPtXuoiwd61{{55R;BJhdDPr;`(74r0>9!C+egtFe3pD$}23Z<QiH<K`"
    b"C*e1#_|kQ#W$Mq?Y?2~SN`8Qbp5*~r`U#qv8>a%T{{$^R;UTH@hh7iReFoZd4ys(S^evEUqz0`~D=5OYvJP8=%ThD03$@JSt+6(h"
    b"LAu<P>%}xU6EVFkr{xJMPBPp@r~2l7OW}qIwHG&fnom1lL<}-r<);YWnE4lDBHWe}%46LE<J@4;fzsv7z3S*xVsOXnkNe3&%`efc"
    b"3aIt-RZ}O4sv0^6aK(I<<_is{QF+no<ZQkirSoZ-M<O}E{9{Fmn@2^B6bDaHS$PDRiYS5SXKuY544~2&tHC+e+|D=wRNf&mkeW)G"
    b"d3;0kT>hvh;cp=yZ4G|TrCnVN_|e9{nEOCqCC~X(0MzX3mg<KrUO)H{*pf$FbP8wIL05xYyc^trD{ncqw$ThKHMw)uVUDg^X}kj|"
    b"r~x;EV7}N#DF`dmH44|2b9@ts(^BdOZNpY@TBrewk+|#U0_eq5;i^ExKlay(#N6@|CxCSP+~z|a+=R=BaY2Jvb<?HlCn11;!u;ts"
    b"a(-Fv6fglNnNRsNYWcYIn@Tm!!>OA?Iv|s2rxi}iV<gf;r0I#n8&Z9Jq$*rEp^~4OKi$*am1*2clI1SA&8J}!?Udu9@{_U8KN?r1"
    b"LK)87<6;+A;2dT)o7K!^mR8pt=(pZR#l@3h6arPDf+>JuK<g*VmU3K*m0$u!Lev4H-|K3nKXA!YG*#}=gx)}RTsSj8*mM%j+}moJ"
    b"*L4G+`G;IdFr!FqKE9E19Aqb5(g$88dv!iD&Vcq7O`h{BeG<96f<TeO%V;AIX6%}ETD0Bz=Dn`6X?cXYn9*yzcbd8+52h2QcKgk5"
    b"&`hcwT|_N`U+oY*k@;iX;sLdF7>URkaO2SW<~_<@7wK+!6Oxy!O=V^l^BJggX51ESJpms9>Z!G8xj7gv3MpSoEd3FG7wqC)aGwJT"
    b"l!lEG0H3O%d2=s0xdt10Urjq((9gwwxZKDKcwO|*){I%8KH|e9+$r068@S(D2b?z%2UA^DwxHuy<Q>?!E;P-(E>-1(Q$ZltXqTUG"
    b"8neJW?vig$Pay{--c-4P&hGGkVQziY4d^8}L&)SH7DAZyyBNulySk-;x<_7E8RHC$dfK@!XJBn@gNvrlH|hyJL72@Lhn3LoEZ9r}"
    b"o_+U>NNw*%y{X@k2$JAA^+SD7O5CgoNx<`O@guSluivCae+)EH0ttH}(&J(eyrH|oZ4m6+*l!1$(G<DzakKxv)N~A7b=`y;9uq(g"
    b"LP+Aa`-oxsnFaI-xr1?X=>2t2miP_od%gds^>x3Qkk&gW>$=c_^I}8F=k@1ONNK0#l)rqFM4qU&i&n`mrb1%g9wfZyn;)RLe-7IJ"
    b"r=YFPH|U8dBykI(G-TJh3G5Uua+on+bj`f5@q~gOC|hQ{H3NT)H{sO!!YCcKk{4*W#?5CDOM}4%P_^^-L{R37q`Fo2g^KF%^74fz"
    b"DXIbYt7u)_uaB)1BFTxxJ&hjfXuz8ZK6fqfJ%A>wi6NYhqg_bcJ>-olQhSgfAf$qyNNgkGZbBk=+L-!+%aU0l<(DilDW}C_Ttl<O"
    b"ye|)S(S{tNy_t+Bq+{*Q`f5`}Msttf*OczSzXm#V+L)Y&kFq1!%ESr68<C9@3KFk6yONKp``Vjs0wy#fTb*z!JY!S_;SkarP^!vg"
    b"I>l@_Xk!aKSM!H1<+Iy1j#x-l0(PMqqE3);WCD7d&yMw@R^Vop%RxQ?9c;sCm7l7qhl?(r5_V6-ZyK_Au(s>M!Ix7E3gF_p)T*&J"
    b"3r?^e1Pd@Q^|gez?1{#?cW=y6rh^N}mS3vXm&|!B1f9xI4JAXx&>R%xYn)4AX5B2w;f4;CgDiu<1W|hm^_%2$!GG$dx)bQA_AUeo"
    b"2mdy`>{j)b)qc&-{^oW6F?K<)kSva%q0-tOI#qsJ<`7Qn4f}j*CYE%#6Wj>dvn}gn(Wbx|cR`DKZh`9{BoN9O6ZUH_R0QMKKtL1x"
    b"#yXw1eyo4*)@+EzXQmT5Jw{M^JiWMbUFv|*-<N8Nl_gq`i7^Z<a0osVZnA%Rs{fJ1F%I7FVXcR8(z68p!7Z@(ynkOoMY{kWjj*bH"
    b";IOn8j!KDay&*ub<KDJ5k~?dOzd_aZL?7g~ljnWzo0LF!p~7eS75fiVVDU0v4`h*=^UNwC<;6QWshk4BfG7x_kHvASyWj{To=TN3"
    b"l47(Ctci926SL$%3E6g(IT6~A`3lY-{^-&r{bKn%xH<@Ast6BIr71tJ1sPnso7{7pU%+aoE+;3|#+g%?GGPTykS(b$#ka?%=-az2"
    b"F)YchA8gpBW#y1cr1;-p1OU@A!L5CsB-IAB-Zm2|!F@<fG!G#wET`3miUZjqf^0J4`1(mcY?8bz@W2<bR6K&}{fUoN(_^ee65A6|"
    b"j68(O3iMc3q&&uVQaOl}@pU2Va$f(ODhlK&v<c&i8Yno^iz@lc!At%`%HMUu%;J>9Sc`192AD&!oH;LxtNY~b5xGUK!KPQ~(pc<r"
    b"@GIq{!}M4Sm_(dez+nvt)$H~y;y*h>S(!oziALP={v$K9r8kV^dNQ31G*-@6!7PEue%F=k>Q)u3>EKa^tVl2fMAHF7;qjIX*~4?O"
    b"_JG!4IWwU}$nUWz{OmS-HDzW0Tpe)pR`8H@X<{*k)$5`aL6r9s=oI^YOKCyoh8l0M!(v*826GI0idz8|5BU-!&Te_f@6dZk)1P2E"
    b"gqp9K=3MY=_a3N}mBwoJ1i?TCNDwUkjOC~e#lW+LU|%p;ea#>A!|ml|G_&dlIGzccan)X?v51XI#El?NMXi(rZ@w;eeW(!!8Ovb`"
    b"l$jHrx-tj{nx4g@8^KKgU2(&T)S&pO8@Rn_$4Q_>jxMK;Cl|LBd1hWS!Ok0MjT3U>XUnRomLq<l7D<p>k(ZfCxX+95QKq_TunRG-"
    b"iL}0h;>x@MzF}04IH8_Ul?>5BM7YljDuOVxXr?Dvq(RqFxghku&^q6sl!4H?JS<h=0yz=VZHJYe%#0N4^ww=){boQkUUKt_3vU6G"
    b"&$WCL@38ZRnh;tqzg0km#Dg)XSJp$ZF>nd!7LX;F-~lwi!^U*K*u90$#ol>=UTS$!l_I1MWxWIf13%#s2J&SVki#@`#Rr_AN3^)@"
    b"Bj**PyMrHEVeT5fKO4drHJ|j^#(!nJ=Hod8xw75(Z%`d;OOK;_wJrOc>#NEgYL7#__rJ~Lk-zHChD3Ts&;HIgZ)5JqnEx?u{l)zq"
    b"OTiFy-u>qFfKo@wFpywSSCR*HRA*))=l;V?9^+K@Hvm#qm@_~;v?dce^>aOmc4Zp93k?FxC7hO5=+;>suFIw4CX|9&p(TqGpLeC|"
    b"8d%u01L_?>QEYV<J2MIP?g6r9wGN9kFbA-<Es!?-S)bpa^uW%$mBKU!N_rlBC&6xf<Xcy$F~CKWvoDvXu0TX+J7>r#Dg3UC+Xpff"
    b"YI-6S(J9@WY7SIj2&3+vd0agN!-xyU9kMz+xDlzcn)&p*Nr{n5wY)BIpF*ojek?B@fr&;Mv;`Q`rnpT)>S&%ZDgYmerv1cID0}h+"
    b"#d8a4JKP;HeK{o4fNp$EXJ|1)Le@-)qF?bEgw`F#JR--}>4ZWb9NnWICLqI9wKny!^cAnFrTY*ltO89n|8>6><J|8UCxL0y+vivu"
    b"P!FcO&@fPn>D=g4S0MptkG=@c62UxZr7;0;5P+&I2^}O9-M9(xCKcqmjs`vU_6p)&r5m;d1=VUTDJYe7VYNEKvvKT;bt{2;?SR7!"
    b"%c@>ccqN7Riq^wzys9hz3A(bZiWK1uH0TG+0%I9AHaWMNyhx=>+=jZneSU=1*R9UIM)fNLR@8li4%FZd0Um<B3qms<x`O;43??pT"
    b"cyHsjCI0Kr8k*gTeARH69&nuhY0Q?s=JO1+9wcvLuYSLtZ{C;IK$qx(EUiV%FW562wi!@;M>TU#9{;h}m`RM)5uP8|!OurfbUcA+"
    b"PNqncDrN;}Gp;<CJ+=c)*N-YQQVhf8Qug=6@2FliA1WSq&DL|}>%Pxf^*wGcD-EbR*PcI+U6$*ixAQwDfKg_=8~HNZIP)A%u{}Ar"
    b"-C$sNx%2e|^;{40{ZW+!aBKyBS%26$<M^>#fpR9Y;<=L(TA1zxmV(QC#TdI;ZUT7S<K2<V_BEMF=$iyeGz2}oS$JlSajf?#KAA*#"
    b"H8fj1UWd$&CS#cD;>^szM{)>G$};?_V7zE-CIrt<!B5xFANL8#@i-o?7sU}CrNnD}L?xf=pYP63udfjYE=u8fYK;BZ1%A<Sh8t<0"
    b"iA)K!0dPO5zOlNpoZ44i|LNz?k8b~8`T2hY4dtq%UKLkt1L<+x=rJMrGn%)<fpe{(kH?<LzB>DcN6BL1P;QOaQLwhUtOV?nm=<^f"
    b"w*NR}NO*&zKe&-`mli*+`VBgGfW}ug0BA9Jfwtz$$5AJOUlKz`HPD?3^b=kI@ZPv#pu>02lJgCE_YT_r2HiTogC2a7y4b&;fc*wd"
    b"^tJN@eR~H@%fS<LJ9-CgYTOg_>YdcLjhb)Jjd##WilCW(`$qu}Is+TWn+C=_XP{BtQn6>oO+2FMD?EG3;Gq%N-PQZK#332?Nt^;G"
    b"-F<=X83LoaStty2{tfyQL1PRR8EDYm3-o4Hab3ZyqZyVj(4FHu=<7G=3_%}=MCcwtOZqqH;fhJ&NvictYW))z530unWuS#`(85C?"
    b">q;O}fuIL?e~bc^`Z#W~`Lw}wn>@x8$CB_vH;N|U@oc0b#HqvAn8r8`ajd$ql%8<B#IaVwSd?+R!Lfm$#qfn{NE>gu5!uocP8}gA"
    b"iQxE-V+%o5R7)C!L+UmeDG=if97{N+4vuFyR?{YPVHl?{uA?z%lc}*lRDC?o-DFhaCoFJ0Wa9$I1&%EoOW{AgZzC!whsm4YNcgay"
    b"-I5p;8jeM<BS$*mnBo}i${~GR>b>Sypk_E$Cj<qG<0XzYoG;dUPxe(=cniM`-Vx)3ow0^7p6G#SfMbDyW~gfd++b43@Z^Q1%THYr"
    b"9J@GH#P{>OG{##Y-coNAT@1%5j!B7Bo5&SYt07VpFy24meG|u$nLJ&bOe()|4rE2cH#D~RIsmO0{VH$(>Ku(%e;#m_8qB!Sl}8hw"
    b"2`qVj0sL@Xxui~pItHeV_=HzS6Fotb3_%Zd{Q;Vu^NLE))dbIz3g4i`2WYT3!-s_Y4SK*_oF)FSUJJ0J@h{N#2WSyLvBm`Y1g+kJ"
    b"3baX@`U%u5zCbrR!kZKl2Jc7jDGK;u!IdgJP>BwLW&^v}psp5AR6_=u4Mrq<I}3k)fCd3`ZXy3kXqD{sZ_uRqR(4po7wEohzJcz)"
    b"q#$+oF99>INmBgGHxSS+%crboC~GQ8PgKo_dlQJJo6r2xf8>{t*ays4r=)n91+%yx*^_~mZZFWc<2z_ye{mr_EKVfS1a+6aK#zCt"
    b"q-q=KJ>M`8w?~<v6=EN=;`Rkv${zxeh$@;G9$%ns`%!iPGic1ijr4>k0I5HOCOtr3zCm02r^V?AT9O%PmSu+z(0$UUU~$&u1^WId"
    b"J2WU0wD*|S`3CL0)F`1ErQ$`krM?RU&)Gc$%ypguCL9V_)}1H3`m2~;0@09aNPy%~Q=9B_Bi}#LH|UE|fu@iYwy@rLffhRtc<|4}"
    b"dXH&N`Y7hf=yUmW!2!xzt$}`0ok$0C>G&IT|0M+(r67_gygHgu>jBy)9D+8!L0=yh2hPw((ED%D%?D_O4AJ7m!;4f?e878)0#^h*"
    b"n!G?4(L3nkTh`)BAR`P!lKBnVUOvO;4&hn1zxp&x`BEd5QH{NC(2Z}4W1zVg=yBtxStu`E8dZ$@k#8ys@t-b8A1(-~i3N@%b)J6G"
    b"ed*5Afi&qGbnm4*N-DGP|DuN8KLW>^=*5DW#WPjeo8_|(`$|t}7Ru94x>cb&yb<xD7HAg!GZ20LxrQE+AvP6YAurIEhYKFaCl<QK"
    b"<VE%ENp(RAr26oZf@HodPQm;n);EY>0x>5qfy_`KquUE~`5iu4>brk~R=+_rm#zfNz9)NQyy-?ta&|}(^2hj_>fY1h9MMOri5@-$"
    b"lDz~xDljse=`$bMx0l6j^!J!XZ|YOl{YSsje8jlnH|To>T53K(b7}Gr@Objl-4z8ai!XRJG=u0JwD%3V^$wbb-=J6Tpw-C>bmI}}"
    b"F&w`g8^#ju1=?Vs={+MBMt4#F2Ccr#f>JD|Hs4ZsfTjhB@pF!!diawY0KI#tQH8R?VkcsghZ@PocnhB<1O511N%oeo+YB^5^^n-d"
    b"`2K{ZV(|rfEWSr(g6DKA(E1P1Dm#qJKp&o<A3vw`M=gM$?H{0J@ddiYKDYS&6MTbq-a-HQ2yxwSYNv_+(<8)mw|<f`qbQ(EmXZ<l"
    b"Tf!hItjoAt3^=JPu|w?-uKydm94f1DHo+7022mMIfE@Ne6YPI%)(;(U+{ZD&CWHuBb5DNsH?^i?jg>zh)O}R`3ReE(4Vs5umE&lI"
    b"B9ZID8b1z#{>9J#m$rufM)NnCztQ}S=5I8Aqxl=n-)R0u^EaBm(fp0(Z!~|S`TrZ5=c)dG`R!lK!SIiOAN=9U;}Hq}pd(uxPCowq"
    b"an%1;uH-rR`NzjE@qEABEa&IdA29xXvDyCu7YF@yYt?J_dO~X@bo*_7y&NnTomNNa@~!!xFD!(?e6Z>-1fdtN_<p<BjoWQu(OL9*"
    b"0H*WH^MeI|r(5CK9hR#<&htgS`eTtF;_Qj4C-nQ>&b-qf2(8|{*KKjjm~YQxe!Xf5LVMX-4BCCZ+ZC2vJYNfK_%H7ER`Yhh({C^0"
    b"WgS)jfoiqC`~fV@-!ZMZc-b2adOcp?IDXk}3GsZnZujTHAZ`s7%RZ3OS}Xu-uf+>(A?7;s);eCqy>`Ff;`)f`w}1JUe_5{9ANgUv"
    b"{9`xB{<wmSkMpndW}g50wK^V7oAcr8_Q%)ZaQ^Mz7-9eVum383tw6vZ^N-}RI-Nh(Ux(etIbD7Hk8}F9TK$iYY=0>BABHae&*kcC"
    b"b6qVz7~!XXeC$`()z`;;^>z54$NBR2e_;?kSo*cv%{TkaKKa<Kc7X9?bNblLzcN^R*#o*IO8R4Q`*1g>_)0IQ-;w0ivdM7$;{)LC"
    b"8L)GDxFjhfXK_2P=3ig)+s9%aX9)WQ%&b1r`KclS5F(?SJ79_D$9cRt-+up?Xr$HYGGLqid6j&@)sMqIzkM9P4%gM`BR+h6txm_o"
    b"e!1GmtB>>H<8b-<xN^VqgO4~}#o6%y3xV0g8R=k<<`?*Df8N9l*qYI|*`LnyJO|`-b6#KeB~bRYEapJsdh@lzKYo9Toc(5kKF-f+"
    b"zFB;1cE`il`C|;j4`ApI{G%eey0Ms_R$YPJs{Uj*@lS9YHv3Ns{%C&uas_#St!)nbUvT)aiC@@aM16wQ|G}U%fy#WfpYMR&!`H_j"
    b"|9Fl6@$m;R_wkoL`@bqkAV3fY!aDxGDmSO|>DS*Fm?N%ah^m>J^~ZdF`}MKlHyA9LU_o%Ni~shDI$!e*P{wRTnP2krufOQ~_^><X"
    b"E3ns9d0u_(=Q$EqQ`G+n#<#wlnC)#!(8g-FSS``EkRKrDcsZYb`HkUt-U7lI5jD!5)V`)5r67-ApJI?rDoc_q{Xx6JZy*21zrWpl"
    b"lhJ?5ko<)I&IP0A+oC{-=M;VDus<Lh5BkCTHtP+e|351EqRcm7$>l#jew{Cuz|5(x$mJ#h7yk|6K@{4pzQFPSOQKPIfPrc8KN#@;"
    b"^}1J+(Dwr7xL>#T3;2Uk56!i*;NKSzHdir3-oF&;1Jyr19yYxCckk=6`t1$qs*G31^T)5jJin~uudl<`Kfa-F_VZJ`+5FC~|Awvu"
    b")BjA=f1wi=>p)<Pihuj~<)iVE=Wmq@1JoDLReoCiHv|D<Lvj8N`aS>p8~pm?1YrxUsLu~tf1dx>bp9}ziqhQ$V)z2xV;-L&${|1&"
    b"J5N7||7Y4^gkg;SgRT1YFC}hIm{k972=xcC^98zDMbhc~^($ii?Joohl0wHq+J1Y==L6%@*A)UkhR)wl=^P?_HRbnoRaQp+E1O>Z"
    b"{Z8M1Nn4dNAbgy5^K+d3Gr2vz@AvufxY{p&{pSw%4<_5+s-;zy{r8H1@g+ZQ_6Kq7|7xF3G0(Rk8UFg1iO&3=zyy6S(378Zd~?ZA"
    b"{Jwak)o;3RMU9Bxk1^5_fagzS?~gzhJ=?9_-t6Yd>W|HSeSm5I`vv`%6C}uZ^~=9~Fv-0;?pU`h_|+1Ie~gLi>16cFTNp(L`785&"
    b"K@v4t9FA?>^4@?v>Zlt2KOhtAHfJCMIGEVJE6RU}wrT2KZ7R$0`#B``KXNE4a+v*#Jo8*4dPr;q{14v>WLH;oS^A~6_Wz>p&9)mk"
    b"l0?Dx{E8^)WCf53g4hTyN@xa2A~VtARs@)mn&OEQ2n5Jbf(R%A;8JSMsrz!z)jZA2?Q>@OY5MfT%vJwJ{)xU|K4ENe_i&E|KuW4R"
    b"J*ZL=h;TRG%+1ZrZ6Pj7%pJFK(LHfqcLzPK5Fl~%B;IPXsFfg=#zEdA0vdvlu8axz(FQ6I;W+Ht<MZ0yqisE>Wv?Lgu>-qd3g_9q"
    b"Z<e4{1-!%!p-m3ADUk)LFwWS#N#HkQ&re1LiD(te#4txkFID4O8{BgCNy7sUxZZ$&?EJCeYh=jnpDL?ixT|5fEfa>`W66s-b*J8N"
    b"M!+cfW2pHC`tEDRepmv%$6@EZn@oZ7ICDP&3K1h~WfbA5jr_$jn(;;wTsbhs;c~Wc{JHmoL*&LEm#BcgyTd5Bfs<?Md>?oYuUf*Y"
    b"U--=P0yA#86PR*q9zMXo$h1h##|Kj8&Te3@A<!6!<#MJtg~N+O!Ke2g=Tl^0;f#p<E$R>Pv9bde^GjpobAihp`4emzOZ3hU|6+~("
    b"`@rL^?2!NwTfqWa15p7FZls9F65>I!MeO!B{d0?Ej!q+Mw46-*=(ljhf*)a~*CfjY=jxZ%N%tG)&DYNBZ->3XDs~JfmODwK$J5Rq"
    b"$5!l4e3*l2fCPt|T6tRX2EtCRKc-~Ik>kr*d|W>P4$iZj0;`5|f(Qqzj>D2z0jx2IIgAh<i3VQ?EIK<C7&I1R6r?{nP7rmgjKvb8"
    b"uqQkyIS{OMmE9!QC<NjlX|Js6_2mrbo6!sf^XY+DlLrvqd@F%T;3f!8bXe><?19>J^QrqJh2gY}RN*D<kh&q+X76A<Ve7<z<O^(U"
    b"1`<u+0jwK53uwk%OUTt0k`Nr)>DkblET{aSDpA^-FJT5Z63E2}2<tmou^KIBCF&r*i<fsGL_e8_F-;JXzVplDb6_RlBx*K#Cx^0s"
    b"cIM!O!U#M$-LK>eole431`&}z?$VX*Kl<Jhu*pHWBwBiiI<Zk_?rFv0hyISZQ>YAkB_@(7%cWlEb%;_%<A7d{W6^Pih+Z7=i%%!-"
    b"xKPeye&af~<GWx5{f}^JVQHPeTy~E$EW#!yf&V!7y#)zrC9#56YId)!PRFY6@9dF$sb1sU;Tv(Dwf5U>JHs^@HPTbXfLGT^&pfqw"
    b"In(th+ENoKx7>xbu1|7dkq9qEPi&GZVe)co;5L@Eau@J=eYFg^G4{-ro$&V#arM|Q+^W-(Tp)vlh<eXHx3;#nKv*85MySyg+&gT{"
    b"MR4ciJ3(je+z-A(FP$(RJ7YNOOM;+0Fk3}D{Nr*?Di;uIfBdN;rFI11!!|G7Yhw3<lq>G7KhvgmPP&7y%BsTD9r@D|oqb6qJV#K4"
    b"1AH5`c_7GZA|RLSqa_~vsPf~%5Fk5|YpCKC{)<zD($|C5>M|%rV-m_i7(d`{m*^LCv-UW_4-!-BpDZZ&>eViOt35V%6Bxj1GLR^)"
    b"SKyq#(+1$iu@Cfbt5Iw1S+6?y)_P^(uSCYCCQJB6v{-)isv%m8>#ttbcharbn@Q{ObShgHjSGnIU4x^*Ai%~-fYGM`+*t>3I&vPu"
    b"XiP9snE_1UWC9Fcr>0Gmm<4{5od~R_T5ROCSks3v$~2}U)!kjkY$s<ezWj0rTTiAwuOnj7n)R~kMnmt$!+)P{B=fPRLnHr(5+P|6"
    b"H!2p$AU8&jct0!opSMcIhFW$7t6?ossr&_ZvX%h<9(aIFL4J=1c@6$o432mVFGQW;Y@zQ_1^aVr0Pn_bG`24KgTt-&*70TkW%uZ)"
    b"56nUU(jQ36KtX|5kAs`pmOK7_83SFcDgaC9Rn+0#{<8MC2iyG1FY68Ueu`{lhhA@$s4z`*@}7xD&KpS*;Qs`q%reU7)??E;8yq3?"
    b"8d)HISFFdDb>2U7U`-zDH7oW&whvLf0Y>eaY@=C$Wo#i8;z!2JwD4uUHqL#y123C?V_e3zFXuTW+El{h5=S8J<dms5sgMhWKDUnj"
    b"$s(^zi^{aA%tdf>yHMS)*RYEX)qk3tU0i-@bRL1|6)s~ED1nNj1~n<Sr^?0tlo=1aabm5onAG7d$cw0U3uZU5g*Oz4Ojr~IE#e<7"
    b"!ityH;I+;I#CU}g!h#GAaa9;GqVOT^Br?CvueT+NSvtQYfxqt_gRo(~`_g*fKkA)X=ND&(y}`h&XAQnRg*MNJ{j<|S3Z{kUA~bk-"
    b"F|<-Jt;=(Gadh_esddsjy)@q)_udStpKsp{t--O`&$q7!)+zMnE&P{)+3gLi|7mBx+OApe{?UAQ)H^w|4nP#J-hBP~>})9B@hLBk"
    b"HoWS<Z5@|8oqC&eFF3C>k7Zy9N^yl>m(6#Hf**cW7XIVHRO3^9jgUY=FPv7qTeBEeESm~ZU>cwlNSC$+3@qRWa(I?t1A!WhrmpwF"
    b"x|u%BZ!O>hM|jqcZn7*HqF)`*56>>|ww%>4!!c8@G%L{47tO{?=v`SLByMq#u0YK4qZny>ty+bDn}nN$xxQdM8?B~Sv;2iueP*-?"
    b"gxz9T{tPb{U(z+J3ut@Kn*+`kY#a8Rr*A8)i$^?8In7{st6o-6@XBYh*ou9@0Yd=`y0)K&*h)dHmqll8fe84tV%C#C1=5zT>B%WL"
    b"&)L=1B65*K$4g1~J`9MrMqLZ=zV1D)#jQUbTOa%<o(*OR?Rhwr{G4PZ>h+4~Be6g56aU{9kD|;YJow<}Zbb(s=ny=w8KrhA_Hu3;"
    b"kJ=S`47AaF2xQTYrw*Lqspl<zE{o&AXbggfrP|QwTvC1<xepGLyg)$`HMOp&y7f)#=Dov?BM_TkI3Tpd3p<4b%?6y(0_E|J5V0!4"
    b"t5(2<249CqW{tL1W4}!`uz9S|)GHKB(5lX~&CV3}biciF5%hIR9cUF24EOL;PSBhVvu3T#SUxy*4$n^C^xsxcoSee>jQ}RWjlAes"
    b"*S5kP)%jXZV;LxlcFx1N@&PDHB?9(La%V^(nej3tDe;o8VvFUeOV)ww($s-vzZ9IB0tj92lvuXnSJzw6nevO4-XwOd(;*Jhq|s6?"
    b"YSs4JC>H@Vkc;S-5QR|`09LkclHG?ZXawarmKBg)EB_g}-DaKmUwXDv{xeJ)Ne?^LKV`@^f1(C5(@-fQ5i6-($J$tVuduExS?9KQ"
    b"iP3I1ldfj(P33@*I3o|Q#w;Iv+OVNUX4rKeHjTT!Y2RrIw7En<q>Rigk7;6P5k|IM{XPufG$$6SItOxIvS0P>3Q}c0;PD&c*8^Jb"
    b"JbMO*A!^HA>jm+7{=*A2FhM?d8qEAH0OZeZ7Pr9NEf&PSp;C0=&#e2vg<2QA?y<nclau}#fP*t+7P~~fs@Az5ZOwy6e`>usf7``-"
    b"gXMI=EFkJH{k!Fqju+_HC|GRKC32M%9IV^858|aeb!6kE+Ylb|4hFexDH#xNa?=?H-a>zGD7u4~j2mX2UxHed<nFVKO=Ahv^5Li*"
    b"Qu=BeQ%o&1QDJ49IMzC<25=JbRlUIs6ZANMle~k*9i>t{{qoCF>qSt8#oXcf4~W4+-FT@jcou+th13RhtE4AtV7~<<!d0tg6ogfw"
    b"a(C`ys*R#1^iiN)1Fd`~_hX&<A@S798Q<aD2hn1QnrD9oeB0a0er`p8H-I&o`df6B0TSg@==-bI*&P1@2s|0t^vXhm32|kF=zuDH"
    b"HhMx%qzceZLurvhP%4Q9&iT{gHbgrg?}K~8S5ArT6DsDQAJu2#LI-Hy+>Kz_#BXswB7c4#hco&8ho!$%<s$WsH<SE@R%-4TT96Nx"
    b"(G>4nj7G$>$p3*Z<iyjzV!L$dg!Uz*(GzdvZ+?5bxSKM(NEUcEJUKq6C(nv*tyBj;(CsM7R*Mf@T0RmbaMs7bYlnaga6ZH^iKFnb"
    b"VlANjv+nu1^S*a60Lce1%$CUT>)-y_8o>s#4$m)H<T`|zjswrCR~wBjcR9A7fdB*Yivt1+>JEp!3kL)iz~+`yZ|^#LjeWhudH<W<"
    b"F&D_Kw{5jl@xx*Neb4#2e>8jt#hZ;<>dm_z302TkLsc4{4ZFwA(b*6UJ)3)}=g0li9=>R_TY9J7q1>10l<MlXl>x5TexF-g!A#Yr"
    b"F5s@A%MjYQDCz+k0CF7w5-fl}*xr5!J_Oa7AKv(|FYc>hbhAwoN_Boa-#!Xrx^Lo20PF~_j%GK@AigDNrADg?lMi!moxJ;N*}9Ld"
    b"llT0%Mjw70#$JH?ER3qpaB<1(z`49QMifvzd3dPe{f!4Syy}H_+jrX`5Yp|*!}fh0gqA4q<8Axdo3DYiI>M+0s(Y>W{<t~Wsqc?="
    b"+rIBMyte1=@3(4uyL<a}x90DRCX+_P-`^kkJCnNKsI^;-$==>*JlUJH_UiUC{WcXK?pZIadacnCf9Q4p^r-iZDp7C9GSA-hFHXMh"
    b"Ui6%c9=wQr?D!n;zZBWnd8htewe;Qi$Hq@(#NqFdDt-5lHnNM=e)-u^_u?xY!{@b8z0s)I&(6E2J(`ry>${C+b5}fZUh}g_v)+Pd"
    b"Lp&AnL8~#|_n_MA3xS~a=e|2>PDU`O%VF<`p6q+0y4SLwon3TK-}dOyWHOqx_w8pFqR3>_Ztd>bM705lXo*fP-uIdf=Y6B?42Io{"
    b";ei!OG7BRK@L1)0wk_h&Y2%_Pt3Mm#HN%T7q_l);%f)1C51%~y?6c40hL_ZK%foy4ae&w7csCE=f!NM~Y*e2;yYQDW5a7G$-fuRn"
    b"QWr?_t-sZ%)--DUaO?Y1KKoD|(?97VaJ<{Yv*FoLw*k1XSAnw;SBl$YW*Y^u_r&+I!p=7)dswKma8camBX1Eu>kqmXi3h+l&lad0"
    b"2Ueqd4|HyZ$2)Owb6`lw9zYlhCk8t(njzXevKa#2#R7dL9R{;U0AU+jaL4W(M)sm2Y&gTkEl^gRT;^tQ3k`gjvCxaRg`E%};b4d>"
    b"RlOTa%LeZ@49RR1O&n;B;XHI%Oo21Difi#q(scf#A0MuV<QJ_V)Ct0m1jT=vBW&@qJ9~n)64pe3P{QDy9u4~c$d9@$c!Eq^QmR3v"
    b"=$R_UHNWYfC&l(^>X|Cm;Ad!N#fD1fhqC%!4e*%yY8}F6ghd<$(_rz$^34U`b+Hwtx+3pA!pgzp8Sn@0j2JeYHK-k-<%t_CZt;%w"
    b"$$ALTe#5G_x1@rHCYLVAWvhclIDbv6AY`e6M*G@rqz8Bs!9iKEF3wIgv?11Y84CoB0rDJmM}!d2`dl>pKdSX9!TS8wp9$+y?$D98"
    b"yDo@F=05QLJwOhGegi8GOnLH~uRN3A;+ppW^``V-?&*c8Z;rd5XCObEhBIH(!yDPmW4`3Y``rX$<Wo;Q-_aX0fyol0b^T=w0;!YS"
    b"jULdIs9qrNK30_KX#BUjOLvszR9>mnEp4g@U!_uSoanyU@O4vz5(-K*xQc~VJ@mC~ZGB07O%M|fL_EHAgd_U-j|uULmm|DIdciyY"
    b"MM4@8NuuQ}R;~;{cM=nNX~5#njC*mmVU7^-yeAL%ZP)XbNT&n=BC3ku1XTtq=uao28dE`GS`jNp0s*^feeJWeLgat%dx-<W#0Nx+"
    b"d{Pc8B2Im~cY`T;SA;WyMq`&YA++=4OwnJGKL6a2H@EUq4a6O?oC4`XGe<_VE3P2Qt2eOdV-RrAl5IKj(0=6>uhlA6>DK!4ORL^2"
    b"!_Qq^(;;hM6U{sW-5gS6<1^F}!H&LJ;yqU6dp^0OG#gtWu<CQC-DszptI?cuM}=~y1P5fJVztYg_T+LFpdSJfKxkb;->MNV&El2q"
    b"*E8yO?n}~-W~v|57qTFs>D(>Ton@v7K!Q>*-8-vH$n%E7_cE{>M!^_P0n_ed+<AOHMw`=UY-(9Px6bIWRU1u_8kQmXB!$*saF2V{"
    b">LbX*AhUcxD@QyE$^OuKtZhHmtNBv`v(=*2DhWhtlu6lRJgd=klyfj?V{E#3-)^y)V)ytmcMXC2Fjuiru!<%|wX#U{n-Hs!+bPBi"
    b"x}HuWhunIN99+r4xE4=oA^QB$sAF`2CW+gJf&8Hzh#RU0v3B3g>X&B*t@{(=8X#s#khms!5NH@x+=V{7hsZlmy$27$cyYTuC8eEM"
    b"xo}RGI~pzBWlG9hoSvq3c@)?6SE#$v-Zk`hjhgmu(ln|y5;6><7X2V3cx>)gkQ=0b+Y{Yq$-hC9CA^&%UQ^R_-8R*#H7jh$l3N#t"
    b"P*lG`HQTv0h4n?YDiZR?X0x!dRn>Nzx>dyC;KID+Ml}(zQZ(yC6zJAf5;^#B7h5IV=TP&pU#=F8m(aXPqpS<U&g#Sb*`&VJCfOm$"
    b"qFKAy!VPhP`oefQM|lGky4(W#4>ZVsfFC4|CK2f<p*`aYB+A*1o9;w4VXy(MlF@-Oc`!s3*$e5oI`J3Yt+I_DAuA1{Qia%N$?Ywc"
    b"KpwA%4TOKL72|hG&Zq>z5^f1-F+%cy{}cjofd%%-rwjPME#<MGOm)$C+{4o)J;zz`#6AgP*zh;Al!+wBREdYi+$(EvUs+1t!)qwd"
    b"dTAl4Qx9KSQuy1T`OBH&vW@n6^x<+52V>*_x4he6j(`tx`ek^gO~VJYhg`;F%wC#%gsucH<#&f3Sx^{AOo}`*!jf7W3PAmYZwzj3"
    b"P3SoK!WIOO5;pTsT=~^2VCc(<g&}<4%;H_a9%()LgOiZ<Nn0_C$}NH?jw}ptnhvbzF`+2V0|3)K)1=VKii{Jq)EXa=GlV7_v(}H9"
    b"Z<I#;$9af+#^N?2hh`Q9>=?BYOL5jqEqW9#LNA;O8H7Pww{SY5YW@YvtuHJPF?`ZCAbF}<{R|Fh0&x%vS(OB%F}huw`>ZTgAh?5`"
    b"OlgQjW<z4Yed;)99pX48lw|1QM{HCyvrEfp6}H=Vrr}KoMKyNsUZ~$1)kkn>-(3;k$PkdevNU4RJMkEvm=zt>4xX*@d#a3T8_KBf"
    b"&ytaeduTB-wl|c+z@t1NL?|xnyMkUT_OCA4Dsi7x6E~PBc*3`2P+J0S4vo#h*|X(hE1YbN!sTon3nv^)Tx-~wEu>}<_8YgIjFfib"
    b"Cyr7~jwSl9CW`@xx=AlGzOQU2+)?Yy<Usi+rmBm1O|P4f!Vz`Yo?Q(R=UpkxDwfoV<?!Drn9APLzOXBn*&ks?3ACqFsv{vP@j}0_"
    b"_JAyGfiRM?bP{t<wG#1R9hF)`sYsm#o0r^<5=(r8SgC%eDVAJv+7qkST#PnPx$;LKfLeI&O72V-AV9LYH3TSHSyedeocr4rbu}J-"
    b"0)l=0`w;98#Uu8o`UFHGCT-?FIP#2e?p$CoX1>O&;n60(zF1585yPOUIyo<)-^)1~Ik<O1yZVJS<7<UXkPqbUD6j~rcqeXTxexA>"
    b";^(+J-pWIdsy%TTkYtmM+&hXD&_R1c{#588lI0GX)+Cml-V_~2s5FnmQ@R6UUbtk!O(#bb5hVquq+Ey<yH~ClL`y06@wud6Ow0Hw"
    b"x1>1&&@iho3l1L#C2l;+pOjLkr@lJso4!QqTbV0#@Sn0ax$Hr%-zn(E4O~V#;w@*6erd&X!mgu^(i<`2(5n{}p(Xd{tnP-E(5Abh"
    b"bg5Jr?{;xT7#v?f=<tMsIaws>?&F~TT>=KV6&;!?&j=%n)c@##yJWShFIhZT#%)|PanWIVzbaIw>nNVGXSoAMM0Np(J@f|@6DTjE"
    b"(8mc_#Z<rm0#ov<H&tuu-i^lYL9v@5I~bO~u!02#h~Va7XZtZb)slJ7HnOVHFbC)g>}|aM_EFOErc1n>B<!YeJj-CZfbA&eobTDh"
    b"BuTLc$zz?k9b82GQpY$>_+Oem*A41)Zg#XBqYYlYTCI!waUq;5AJqxr0(oE>lsI$tP_a&ObywwYXyvn<`XyWN<QZDqr((tNE{f&h"
    b"p5&zY-bir$oldP<uhz{FFLo;Sg}Q<5WKczD18}VphhRKZ>2c0|^se*za^Q3?kNU#{xkW$*CJ|z?oDw9qvcl_FjphH`lD3WFc9!(!"
    b"<ciBTzj)C%-SVa++XOSye_RSbRk7{Fi6L52A#0NBsq`CFh3HUjmCT#vYz9N<6dqE1KIxP%)iHzqnH?ybjpr^68Plh!5bJ!@m70*d"
    b"lJVAz$7)P9iQop6$nqS@DO|q`bjM^~As#4ZTUBBazzd^ss#=CqdLgBBx}+=TbMys$$N*zV^lyg2B5!UM#7VoK+<gP(keuf$D|!4<"
    b"J1wCHxpyAPN1di7IQ8^pa>(Xs>{B@R_ZJzmi$^P(vt+9<fqA?%D$vu_xUh;tH>c-w>w+p<-8aMD1sr1<Z6PQJL?<wy5+0Q9V&UJ-"
    b"h1Dsnc?y;{b>YY%S0o|ck}}JOBiUQT<~>o-csCI&(sbvKk`#&&<#)3FIV+fl5XsUCgMf;(G^hysgo>~)KoV17?#Z%WUmm^f4ed%o"
    b"rXFt5@<srGjl!Im>JG7fOmBe=EIxMe@<Fh|oveblqSTS{v+DYv;h5!f18glKcb;?)d!8T1s+19uDmf>4(FI-}#MP1+em=LlLZsO~"
    b"e>!W5idchKvv~ykh=-~TWL5c!RCwy=fHEQ!k_Oz5J$FuV4DmEZ>tGj+3@GrTxD4<jIKr#>W6BX5bLncr+%TU(=wbQ9C6%7XWg$%F"
    b")-5fb=6(r<%c|p`ON8TOWKF$1`eNXMu9UcOTB#JphtcgKq}fIsFYnly%18CNB_n2#kz3JptmNyEt;aU!XzjwnGjOXw;Gz;fhHW*5"
    b"<%j}WUf5gsFhwrV-d}p+>#F<?oT>04v5XfMO^d+$z@~1>#G0&5Qj`%%gojweK?zFr3|qS)>gS?yF+o9vxeE4Bq0nx)ux8(&^aov4"
    b"Nd)Gl9<KscTuvnKVSq}r<1fe-l&aAEth9Ps)jyq30idJ)``*RdbTA4vgk*Vz20`{PFwD=EAm6b-8`~>}x1N2&Pc9Kl2!1gETTgC&"
    b"%UqcA@mh*{d?COVb-o)-1GH+VFjUXSQcxEvBz5*=RzEvM`1#yAKipO~hVjgu$G0K!2vbt?k~L<$oJ@cmQrti`=z~?5j$tF*`zc@`"
    b"$KW+BvJvBPAgpkes9wxa0LSmZE~C&+DZ${%WZMs}Q`j?671Nx>>Y5lGPqj)2Eg=0Jma=5OA=6`Fgv&gHjB}VQrG6QHU}fPYA6rgR"
    b"=XsoryHia1`IDdroJmL_#Q3icn%8CVP|X89%<(49B2h-LLa*M`GNyOYB9XUJ;@*`hkmW46s+s2bR#z1(E^3P<7bX9GYYyy_k5o*o"
    b"z2+A79|Qx$)TK~Bd-_Q@pw`B~0bP*SmP1XcSPemT=f9ntTI(0&{1DC$;Mi{HXmA(IK|LR9ruwLrM;8&LY!i3*n@w!eFMUWG%_7B!"
    b"u-H%GAqr<Vi8Tj>AqINPxI?C<i(3~><<WHzM<vn8B(1`RCUJ!$Z}aQ~yA^Ac%qoS}gK99Wo3cKT$18Y}jSGbVrg0HR`4*7BbvNZM"
    b"Ae+0WiCMRc&<tkPPQs6EEPW-j@X7K*vlX{8%2`ePWLFd~u*8@<+DNn0lvK@_mK&6g<UceY7aI5tl~pT&5~CC6l%>YB=%+eDtKy<F"
    b"B{9xF>EjfU$wZ5toNhpY%v_Z8CMBYj&HB3hDwJ5%5xSbr=}DSX6?nLgD=mp{u#0TFY`uiOS^t#ahx9}M99u_v%@JlMqGFCsT=yu?"
    b"1B?eLICJ@z#CVE8C)5XJ%-kS@^TD&4;q#ikT}dQNR+M)rA~T2JZ?wJ&URx>;#24hJtaQvO8az3<X`xtnJ~~3FpU8qQ#jc&hAg360"
    b"2cD3kI`K==pz!K+5-EpfsH0|T?sf7oL<b;!JUTiqNhX>$rTD5@H7Iql7TA}Uzr%kj+JbbFua)9m*2%7O?l$Y_KPqYWkPiNqcb)mJ"
    b"Z@tqaapULA{E%Gwcnut(7EdmuD)Rcn&@6xU*=J|y=nm|Eau8miW<-c%`gzEUNs=)_qwurr5UiW^iDvXrV(dt~9L=K;Rh1NBb{30Y"
    b"nQ~9Ez*F+hyBl||=uws3H}EK|*jsmY#hwRq_*XQm;S+uAt*vnoW9cm@w*?#kT6J>-UZ`bU5^0eSv2UHEj}#mf`cU!QIl6*4;c_uw"
    b"F8DSYgZzkZ!JQ9pI`zGpL8cH&l{X|>U~YP&C3HPvWJ0Zr(JlyHyZ{z6y4u1R&j;7#)HKqS+e}9DcRX}WlmT-&5J4w%Ni1$Q*IaB?"
    b"=-3cZTy;{zV5^RU!3Z3u>V@;CQdybsy%D}mJh<cvQefg7z4sWGVZeB6><~VWf?0_|sVjtiF9t;_x8)qaMl$vfc{#dII0XG}cuI*w"
    b"=w3MSy(D<AUA#?07Cj87@wT{Qnmjnc-AxttB#|q2%#`=bRgCM*S}ly#EG+)ad?#O+SxaUV*x0q^!3?cfNddHV6NY0EZFn1Fz>$+t"
    b"?zOHSzyYSBVwEWVaV1I9QdXvKJJ8ct%!t#p;g3}TnayRfhk#`00*di!Wg-UOIv}v2xA1|>|M;)go^=w0$(=AZbal|WCSK6SDYMr!"
    b")0=HAKK}bccuaAA0;`0M;DL9GnvU78fBP5I(g9jn%b8kcEM683-?`so3W~d67UCr&b)t36f%mU=crTL{<B`KfV;Kq?O$FKq_11N{"
    b"8qZ-7OC$R`3~^pBU)8SliO29^O`1>OG+$Zu#x95YB9*5OJCk-KHQoW0O_I|9^qJKi9QONmS?ee=c^cHJ$k<_1ZVgeAG2LM&hl<2@"
    b"^;=n7P}U<aBF2#eqAX_^G{QlxZ^{0$4{h^g!N5h3B2`&50@W*p^;PYi+MYrMqj!i8jZDn!)YKe<z_aw15u7*zCy*$8`~|5JeD?uD"
    b"f@z3`FH>Wd`Cv3EvA(hKQlk@;l?cXd&M?m%hOMZ=*Jgw9=AhBOHf^I*L&s`=>f}x3n!W*50bEnFAUB^D0==M1FewKGeNwgb9?6Fr"
    b"^(UDnvpX{AdMe^NEkY*Zx;S=`^L{?AKCd;%NvNdnV6nup!!!~YOytA$5*4vGNF+d$-+BXBUyQxM?o6^v9ZL_wpr23_B?ncNz#-Zk"
    b"<%Q`=g(LJZ)!SyVf}(elLR2^!^^V`9xr=0I9r0IovcrFbDVIXeY<-E#R4%=lVUYy>bZp7aYFje{49g1`Nd>vw&=*>xj>tHX)wa-U"
    b"hm%ae40iO@s3a#`$3E{4203#f?hz^0IWR?$i|EGuW+m}$X1C@}DhRmzP_S@$+amp&Ih2lqlyYnq94&AUu<(tBnV$r4&flxmCbj*Y"
    b"vG2F{cUo?9Z_?grjB2BCZ4aK*cYJpQ{ETZ00B`!oz0>XqMWf(286wIH<&P7EE_%nkoH!vj!Qyr~;s_yb^h3P2!*N0)e+trsA8*Sj"
    b"K->2SbsN*&n5_!<uluK39Fg|^Xi{r>d+m|Cx7+mgYwnIe^2Q^7Qm?f}<K5lbZeyp}+^IvUajP+zjQ24`Uvo0rAMcEJ+p^dH&_C3p"
    b"lejyzn%|oE^~pX=OmjT;M?2nVzp+0VkM?%!JFV9K&d6)DcbYrxnzuJ{8_<bbYrj4LobYQBDu&HTpw`-6!{4c6g1yOJ9qR1YM!U6k"
    b"z1iLy)iC~v+t}Ur$NQ80-Tk)PnlxIjS09gBZ2-E{@<wVIx|rSNTj$MjckoVwU*BtZP3TvBuU)Ho<3=5N+Nihcp65>*BX4JCf7~9y"
    b"z#D#RXUA>r?d&#NP<7XDj2gRpdulEO+*HtpWJG6g-VAy}dbg8$1uONI!tw03nr-7npK(sag^(E8KXFdFZ~GVpVq}9L2M_Assp%UG"
    b"&knzGjt`GW-^D!9<e^Hzg)ru+WjAW|)>fm|Xd~MLSOrv=s~%nq3o6d)D=YHgRTPUFkG`gmJ4vr&b*xMkiL=@?y`(YA`g&}QRs#3!"
    b"W#1Y0PkI;5;IMm)ubYi$Z!dd;p`&8eeAPcaqWqM$Kb_zhy!jFi6q_!1??U{G(uqpBVA&wndmjKi3=VpZ@tb<Y?7|+R07%UC0sSgX"
    b">>u&RL2YmJlYMn?uvG_!vBB|KC^Cvtm|`lJa*jZPqks-El}kw`$9PbpR3iBNkgm``qUM7IO&U=MVc%yNY9<b3-~ukD%hCwGO6hoF"
    b"w0JG0u*nEFeI5n(C>05K6p?nea6yQV4q)wX0yqF*4{gD~D%eRjAe;s>jCqRrV%+&WQ6h^|Mp%;I`IT-P7QC5wok3;EgKJd}jO2CX"
    b"ne({UlJW`EA@L-=d$uyjl_xP52ri15BNi_TZzA{Z&R4TN$9$8?lxqg4MH~(GQXd74F>gW+w1HnI`OvD86WU-9eZrH1zJfHe0Jiw!"
    b"FTU1mHV{>kjr|?4fVTA_Z+qfEs#6RzUP{wH;N-bx#;J+mS4_@H_K$9;lc}sIUdWd8XO&`9FeB^u#|rk_F*q0F^{OVYCQVF7qFY7l"
    b"u!Gx>6*q>ouCnbEu_)R{Q38$MVThEgtdpgt<)Xbk!hA?@CYT8()=dxMS^8w(0MRf<Q6grclr?p&`En$q77Ehk<Can(?owD+ktvG|"
    b"eGO(PN>bm^D4<l88SRpRA+}<ciHk2<g~VUg^vTX^U1^K-ITUGkI4Rq8GGhscwZV)*;omc3B2N?TAc|he@&}#pgCi-2e8F<ae7cNj"
    b"ck%8f1hX|#kJp8C`y~?ddLKCH6w~`yrK6-Yra~S7wmHO@*qUM6=jfeEQIe&hx$8wC>Sw1i+88z9qn|{qxg`KurP!6#A~KXnrJE5P"
    b"k$94zXeg~QXcXnr*a}=Ye=p>5j%%b{CcR@3L({^fw!Dy8{lMo|N=*opg@`Re3XLc=+k`zjh^Y`si*ZHyh<~Qf8U3x2i2z>ema;62"
    b"2*ON9ES0{>9FRHmKFzIOuN2(rbjZn+mZU>Vv-;~)eCV?k%+d!jPD1{)>U1Jsl4QzSOmj^Ew$aeM#q>|+K&j-O6h#y~M{w42WOj0d"
    b"P${$WRa(b}HR>N?GR(T8VJqz6oFg+=ZZ;I}8Z}nh_A_QxF~O-8?>7nVHu4`~V+)LB5`r--F%zM1IgzOZQMFQUTX-=Dc&vpvP>kw7"
    b"47+cg%PvSFdhEOwdsJNXE(g6Mn83Gv3~ow{eMuCkh?0Bgen*Ky8vLwYYqr$0mVCC;T5;T$M4}N<cAV7r<uiX>{RVj@(wC+u>bK-G"
    b"kdABOf;KfKyoQ5e{V2@M4=95brIWzZy+S|n`Yb&YTFTi(?nvsCf6_eV%@_b;#qqug_)X89`s6u+Sj?)UPI~iKC{vy@^~Rl)%&A8N"
    b"SkC>Zgm%KBwdDLF7h8j3nXi(j;eGPMEF`;NbyRQ60yH3aD^PZbKgkw7?zGA|MS1K{LHlJE;{*>5-UH#uMM)yZ=)qsQb049Poo1t)"
    b"TjPdo+LLH{<{)A?0sNT*J7|_)iuXHG1l&KG(MGDoL$n%#GFd1Bzy+k%Z$&}e(HH?WT?E*PzBM@R4H~ufp*18Mqk8>-(^PIzDmr0v"
    b"1BmES1ar(<iM#{S4$fDZFak+VboRDDkK7U_E1;-F4c=9?R)w?${HspycE+ojdD^0N7mIoVOrt?S_tGvzG-@PM@s&M%f4*C*HSFuE"
    b"%6W2yVYsN1W#q(6N1)HG!|t%%t~WuT<}(ZN=It^V`)CP{OxBDu{Q!sX!Qx$xbN24&q;K6rv2cUg@Tud1#_a6VFEJatHRD%9|K-)`"
    b"SAErh`_%i5$4gb`)2SoEA6?b1L40gy-+Rl5IA7^1XS^IO<0l8hh)%Qb;iw&l56+z%e{f(vRU1+{uL@3=cP`#{WlAMvkge>2ZaDEg"
    b"5X6wiLr&tj*Ye1jSu0gOt)a-@<SO<BKw)<vhpp1T>{!iO&T8b42~{7H3&bV5$1vz(GEm){fJdpBw{gpzdODU15kWRz&y<FlOq0!W"
    b"(j0l$J52dRdmsEK4Zet>hB6CYty~-eV{_CSRB!x62}|me$g#%QLm2l5C0NSR;$-;d^C}bO+)zh3WHMD*_<tqgwzS$D`d^M2eLJXM"
    b"dKySK7HNzuk*`v3!vrd^i{Ka&ph1zDGt*#l5XLxnsH^fdMJ-E}SqH$JDIK-7UgUNU>nm(GXScXffggD*G7smN*D2*up_jxNMAB2w"
    b"mS7v=lFcP;$=uZ{nbvh|MrsvD0+E#yAnk*!Q>6$Klz6FbVI!!$*MxT>;UvqUTJQcY9IGfS8e@V~P|gBxMjqO$JVL22P97bVYlDw+"
    b"Cf+2;C4-D3<&@DV>pS^%3n(_G-r$oe?cz_hB{!07k8YpGl;<(izgMrU1|@tX9Xz&N#%Ik`9vK;mOxl!^>IP<>!^m<bkTMRegaPhx"
    b"HOghpn-d?>8VheuQw5~p;Jorm!momfm4oUim(j+KIge_d{+y05yU8r$hjz6Bzhb$I0cH^GrB!dWO}fD&-vF6t%vAbXf+msJxkIb@"
    b"QeL^D&1F((xrd>$iW0rWnY1+kshR>8h*MP?TQJqxt({H2NqK!(wgq`=ITxs#gsG-8d>iAxiF|W0N(E?1jrJ`XBv#LOY>H3ue5zJ2"
    b"qPQ+Xt3k8tO?@{K$}tHNJrJup8mfp+EF;&OjE=^RONeiZZ!h#`)8mhsbyl@q_w=?YG-$0|;UM+IX4dy=JH&3b^0>{kfRl>AHO*<U"
    b"v8T024|lxuXca&aF27#bbVl&mqz5&#2if4zMO~@23pS-8#u>-9>cy(zrN>WzQqR&O<(XUAA4RAO!E7)ZlZRM89Ke_Su5S>%D<h+3"
    b"fr#TH)lWJ}QU}S(Zq{0xtYqHU(^=E-!>Uh;7W4*%V+{M11cFU;{H!{W9Z^=OM$GFp{7-|8fpt}MF|_*;$X`H>Z{kU?mC&j!psFj#"
    b"F;xXoICN0s>Pt48t_3-8M28?IAaq-O1(kz+tr7FZ2eTuy*^f=M+7_Ma2>ERiV3HEDM!Gl~_6{*yt#jNR9=>zVPLIE}%WDo3j_O&!"
    b"B+6iFA^=%_NEVWHP`1hoLn%qmb1t)PWo1xnsJWcUXt&7{QwA66u!b?8TcjYf*j0pfo^a)r5r)R$T`-fT(&~m`j7oSrrT`(v@npt?"
    b"5f(9K02g}L*egDO9F{P}?55|H`ekrt8PgJ@xkAH}<Z8(5N)9)lhLI-u?3lZfL}k}2SsFB*5chO(qBc*(jmNOl+_RSgXTD72V!p}R"
    b"jJAmQd+E(@2C2;5{h}Mm`r>di*G5L%)SOGDw6b?A550>}Jn`t4QIl2D3^kSNk}Ms0pK%OMfGRR*d|RW<-<625X-+e+s5TIZ#nd-5"
    b"L|nXgR4`}*;q(_T<*zK7X}m?Upk`gu5b8IsE=FBkzpP?z2-fRmTwO`pn6A;k1ree$lz<1Q(nAm{l}8xr%@u?pVcwIlJQ-?`p+I{n"
    b"3WSf-Gykf?CF?6%mpXwp1c~p~g?k$2(?n-DK_M2D$bIn;vX&RuCZ<4yfXtlCMsP2yX)4|*Wu~s-)oK|GQ-rC2DDm)W>1sSFm|$TO"
    b"r0WT*aLeTk31X}w@jRyZ^g;~XjWQFAI8E1Bu2xY@mD&MK(TjErk9aRVV*KPOj1!@h`^GsOCi!(Gd&4lc5Qfgytbm_pA@jJsjG8*>"
    b"TXgR%n~hQmpK|*q0c1Ls137o28}~OE9Lw1r1U={0lJvK#50bW|cM-aEk!K1kJXam<ot*KfF<EW|)Z=9~0^Zza)Q?$>sn)T7LT3O{"
    b"F|`uqP$@b7MN2up+XBF!C4jUBDR1hz&PIIkT1J>B?o*jzq%wAPQb|1~IpvLDGB+&`0>w>Vp7u}9k9#M*(;;9Bd7P4It;SC0om?W+"
    b"adLD$kByV7xJxCQaMw<_6CMjik6Afd4h1WO1BtzwA~;@xxD`F6wfq^3mgUN+B3CvYT4b;FqmAZOQ8=CYk$r#xk{15dx$$Ry6nGBX"
    b"PB?tVQMQW-po6mr=c^aPehlUm=@>yKR@lPo*<oge-|fg36s3W9%mY$5{G=M-ERo!E@({n)2Bf2J%1Q(duTm=Dt(dN2+k-oQ;d0vI"
    b"7lt8%aV>?h#4!4pe(NMTZHxshd=@Eet$v{oKijQMMWzJhWUgj5BOp-Pd8Jt&n6~p6)mDs#2%?>`5w%4gnUvu~_MTBrlxBRBXQ`o?"
    b"X~=f3Y-NFDUu(7+@=G}-ic^S&tZ9;2h>fI#nWStfRfHUa9iKvrjFsL)t$h$X6rzG0(o^Xgvd0A(R-wLiGnauhauTXYsE8(rB2rS3"
    b"1pUtz>&(nRc^mTcDd&V#6w{>p28iVG%Os?Jj){v#cpQ;qP|OrZQ=EH-hI&9oS6;NJ@%?YFI*?*J?7zd|#qnS`Fc%2@l+kj_U@(bm"
    b"<3vlqM2>5_%>yz~jH8EuA6D{i)-o%f(OrsFq5Lte^jayLmm^hU)RSJIs!Ea#+_dQwBpFI9s!-uHHI}x4Ko~nV8L-LROM0w0d9k3("
    b"=7g~-JN%&=G}+vBFOLc-^9JU8#_TyFC5S)n<V<Z*E7VcG`|K#R(k^o((V!pb?WPClOw|ySrJyA?CZP5@_WS<D@UnaCbl-Q6&rXFi"
    b"&gt3EIsEqUxaV{a4=*pe!(QR!Xemk?GDT_9o3zzK5frq=ATeHo>m;}B2q$G_QD_--=g*ent~~`IjK@%SHVJNkWVEu%Ky?x#rjpa8"
    b"=G{|5jKNr$g{K?Ez3foxc~zL(pwRUAx(ZC&tYk+co8mfRsRZ*=r)bKK-E=a-nw-4F$OZlqBi26ChNPY5nL}D1gJ}bj3eRu|#i!xT"
    b"xf=mbQ+hW%Ip(j4?dS#Snoz}xz7+GR=G2ai3{FJMkwsCt19TFTBXKl_$7*3-qg7UjLI8EVTQ`dQNu0`HMN7`jqNIbC2C5Ct<izBA"
    b";ob;Z1m7wc899nmyo!56;e%W|Pm!P=-9jhG4gi^ag2HSAK1T-4&ZsoB01jA)LUm@uETauMmC(*InxdWd9G9WGoc*vwBOL@|>QR$a"
    b"?^X1nCI5hu1e14zM^jdXb1o?*wgWZgc#H|9IpCnedPD_0-E*;}tQD$Ge1A-JRTKltw9Xvtd<yKbO#$4sxtUXnX%48sEElz{<9JM$"
    b"A0^QS4S{TxIvl*j;_MZr{Mo>Tio)f*1RJL!jrIjLY3Y#BMP4}RIxzXk{^m&#YntCgsx0+9&pQ4T6Pc&tLAc9B7zOdiU)b{tgK_)O"
    b"y}yhSF9``=c)4p{!v|>sm+?|INClpSuciC)O9fX(6XMX((*O=Ym~EJZibX#<It3DA6sKQ;sp3KPg8y=Lc8-fXKiZcts;w?aP9)d}"
    b"XR@u4Kl5(4YZz!HQKJ8(k<=7$_(}9t{ALPA!FP6u+yZ@{hcjJ?GZ85s%>5KiIRuC-k6RfRy=?3*c#=%HHmBycLe0p0LEKapUT*zW"
    b"f%K`rRa8RKisJ>7ExgFLfMWZLxXRAvOPEj;PGLsT?;LknIQpLAt>zcdQygXVT>2pLy72JuP(_)-LzYZ5XZ$YbMt3tuMdzdD{AO?8"
    b"v77wlVf((mh2pdyZ`<Y~aMc+0=p7}HWuJRnN|CbT8#r@a_~RfFMjE&1+axxc2uCCLp+?BX^iljgv9NR^)2^VSSnnxb?T8v>yy?M0"
    b"oA|JP{AK#_7d+-}C?_#Hg58JH<y|oImyZ^pI=Y?lzD)Y*XZ<!s>qe?i#kxt#E;jJgzi~Y@Tr=r@iU=4aqe3x-`lm;|Zv-tcsPvUd"
    b"n}CZd5dxt-w8SLQDpFII*VC+2zLuSr-R3n5QBlJkXKnrY#o1fDCt;5@w9=Uo$Nz;TsW|$#NkU89))e?fTy)B%<4>Qe^5EhnCa%tL"
    b"5QyWTP!fmJdmmU5E+L6A|Ef}UA~fga;8XMr<Ywq?shpw8qK$1u_|&S1z}BK1b^$it9cDSnFU*sp4l1CRfFr6v`XC|#w&r+au8FzP"
    b"><REmXOOcYYl{W)d^-y&lYggHM@F=fF`$Z%el^I11CZlMbTGm@m3>6*x(Za2Y6t$G)L{=+Q3ZWI*Bt!vr?p5nJDm74Ox_+bZ5dP4"
    b"D|ZQ04VeVA7*Vw7a}kUT9XmP5z#_C<jwohHZ?-tJFj5&RPoA_$sWF9+Q$fZkGO{^=9jl&LB5Gqy1%|P&H}?G#Q9FRu;eMxLI{`6^"
    b"KK{Z_fZrj7UP8|%;dD&wW*!O9N>uMY;BMo+6-x(f+?G!GL6a8nqOK#MZYN9+Pi%J)-UXh8`BJ2|dB)L2RjXC&D5SZ8Q}|wmXi}R{"
    b"IK+xTh6o6o(4U1IEN(Kc(CaXABP6`CC=4XV?<HulgW>$SujLAb&_qY+s%&dZ^Pa9Q?&f03jM(<XH-&L^GA33DTeTmgIBK3p6Okk`"
    b"*<8t+37kT=Df?}N8b8gv61>J~40VPn#0)yb;+NDYIXwZafG9_Y`Si(<zn~s527;ohx+&=eiY<}aeb7o6GJ<F*p+V0uekOTM`?IAr"
    b"@-f*l<$y!hW{WHlFtv-G*q1za7JeiQ`9UPX40K;$9L}@hyZ-50;AkVxBnP}0S!BUZ6tPklzRaybc3vX29DrKNR9zsXR{_@9oRgr_"
    b"o^#37hz=>>e^6*vVzkO_$GeDzK?<EJodUhm)E!||PLPD)u%(-wSh449Rc%8ZWY+YOqM$fSP7Ns25SaF$LV>cC+Cu>YSR+45fh*~C"
    b"RP>at1j|9J(~$US0*QYEFamJWJH2$?UYuQ?qvz-qRV~@?=>k5W{LLOzy;AtmlP{0Y-ymm7SM|<xPJ($C7$*FCHld&UJ16h{ieH-Y"
    b"OT8_=?Bice>vW1dBZ-R=u#g@F=voD>*(-WCzC9nEN7i9D9n4*<@H8LIBgexKy#ULrTJ2h0ec!F^s}81`74|sPCSC|}YmJ>9z;Af}"
    b"R(pSwdauKIt(6<)z`3w)fP3Or#J4;!Z&k6IbTMv4z8<ZDatPA;T<egBza90vu?PP(_RRS_PHxTh8+5sthwT>r8Q_5y5u)2L_pqtA"
    b"PX^!MuhZTD|GXXcyZHD0;lM6mizZ6;06H+m?HA4$)ig%6_G)uH3FcEmd7Hn&Qyr;}hVKb(Z$R+R2j{jqfG&n#uo@J|2=+6<&<1ce"
    b"ORc=>()<=L2%(7llEyYD{H`iH=+bSdeVg>RiO!d3Z=sJDXm{>dyEA0|Eu`%d)$zOBLXE20D>b=$n&Jx%B-JYdvk0+UaK6*h0hbEr"
    b"g#!-@kmEg9y2W&vaQx9OrY<bRPxKdUpi89D)Ykd&v2`B#TZf?=6IRVp)Db`M5+uI{o&ZS|_*Ga3XXoh9!dkB}y_oHeJ%^k!9`M(@"
    b";N}+po`7)42zVUQi_7UE0+|DTn7}C3M*?j!zj1TGArNih&M5M5?$R|{wfS~qZ*MNiqCLNJ@FC$N98)l-O9BaNz<7w?n(A9iecMsr"
    b"+K;JTH}_ie?N+U3w1N-UwqnA8?GtS8?6w0P4nE9>V~xU5UXST{ic)ZeJ4q}Wj{N$Tuj{SWK@)%O)EnsFPe{DiQePW2`4w1K`kIB`"
    b")ZjNW@aye^{Xed~;Ww(S#iMGA{EaW(zE<DAJscfItrn5Nqxbz35GwNS=mKvZZiqmP?*iv`92JrvS?T>ns?vRwuB6cw&m}=L7eVDq"
    b"Is@aW8j66Vj^_*|oK}&kqw7{t6@H2xx|1z?`!tFIOb8HFMR9&22u|u?!5Y9Q-iBk@E%oDMIb8&E8RCb|m*t3Jj*#ts1`OU{3n23A"
    b"J75X_ih+43Qr&yt6agB2fA^9OjKgKTK&@E@m^-C-?8rU}nEa%0?unF9Z1Bv)lf|1Qtl>bOli%dbZ@rB$d>Ve|W9<C>Noo;ZQ%)NT"
    b"=JDosF{6nc(IbZ+<t#@})$+n=7-?11@7EwDeBduj-a>eHNb~aK(%%c8m%>GjF>zAg`goG!x36!}_D7onBaC`_7TzqUQwuf|Fd0jt"
    b"RupS=@wjRS@S*(<s5FzZTOiPll{Ki9_k(Xw53SJ?Mm1M0-N#Pyr0CQ?;vfqgPT)O8gu$?f^vt;rJazgfW9}};L5TYeC5iNyk3d|E"
    b"1tUR6){?b9S{E8=$~<^*=N9_xZp($GYB4-sHSm*g7Aiu8O1M?S#Df|SQ^_v6I0&6(Z0SVBU*Il?bBW5?0CV5jVLaB_!$qL&N;i~g"
    b"`h9q0y*`!~21LTWv7`MIK$<c0IrOIqe^RIc<ZA4r{|rbX^QD-lMd+wsk~L*FSlVdNEe%Q+#R@c6kHrYFOoUHTrIgl)Z6FAx$kt3G"
    b"tJL?vDM&wWQ3C3|wn}6Y<xk7$Svv^;7@Qu&6VEYAEE5*ouS@8GJXsD&V;GG>H=_By09>Nx2XnGj$>0Dcdz%5Rrb22ay6@|%weI_-"
    b"`aZz8_fru7K7}H0-Mc&2x)0(d8Fbh;_*>wAx+I8#Nx><IX46=fye>bxe)jCB_ojP!Jai7vPT%z3qCFo0(B#7dES^Yd2k6QpB(4Li"
    b"jv|SWujH?h_KSfD$qA~qD@s5TzedI{L*UUtC|;YpqjSp#7S_~RVR(WaN%&lVB;aVQDLzbCLG_DRHuZ}bucW%<Y509|^zd(!?jKmP"
    b"^V%jpP|>-W+;BzQq)8(Z?Rcn+EBO7{Ps%Fc9UN&V{%l!bjhK#rAq+mm-MqQxDT4u01Luaz@s?3c+T>Im6U=_$XfIWlqVOTk+L-c1"
    b"Na^OPb}bV1kWz_qa%ozPYvpyyJu)m@lPybI8#dhC6-KPZFANU9r667<(5|8MwPp_sxP<E7OlM&LDtZGBCTlGNPp|aZc}{m+__(Y!"
    b"a2MW7o43)^W(}BAUebTQL?C)gNkgQ#l95qxGLp7{@v7kc18JnfIi;n;BC3E2#lqMkW0<JSN!qYUlL#QLW}+MT11O3xY^Cg8q*mkQ"
    b"!s0XIrBIUzdu24KzOc0@FMKehmm?P;a$Q^44eg}cKP3bJl9#~)p37^Q*aAO7(MG5vrb1yxW(tZB3$dC2!7|}JzBG>Hm7z6B28!zb"
    b"=r;^AXWwaq$`+NIdS#)U{jH6+WTUP;Zzk2i%bz%tXyk%B7XwP*B@s&xxeKbPL#ayRI<-^WF~!rYXV$4?)6Co2s$i7SoMqA01-+Hl"
    b"E=#^!WHAxVPIP)1^G0r%pBmwQRBy%DbLh+FJI3_ucGj-lhhR1~mE3tG1=`1gYnRt-U4$W6ON?~rL~Tsi5)22nGN>kzD^)ma>!IuG"
    b"0Rk4!1$`IHN?7jBeIy;fY>Db&D3-K+I*;ZGMv{#<mK%+UnBM;YXF6LPM3{+fKEEsRw;2rCo7_}5CZ0b|Y#~q1j(W#iWDJQcttEMH"
    b"^zRv4!`@(Mop*;o^-pES_{hf?o06U9cyZDy@&Q(ZLgJ$U)L@%yVQnT_#=B?e3ELYo$3%ujjSS~8vd`P!%>Wca`fk?P+4*i}6LO&6"
    b">;tUYE&SJ%CVRw*p@o11p2!3O6VVk=FOcYOFes0hSgEB+6%^VUnYStaV7!;w2=Siye7%5T{P{hz_j-YZ;pY+~H=-a#rACWHN&W{z"
    b"=xGo5H!!J<W{v)#-!$_(6|1G|G4KOLsTTZKPe3)XDE-7=?H$!ni__CIq~Dn^W>5*c(kpOxPd*xVVf1t#_z&7W>^zJW-p04Vgs!j!"
    b"T3XxNR+HW!FZh&15!Kzv@zrDU>LGQTN`@?A`7;rb2%#$04X264dA)kXMq9PqY_Oaw>j_h3?Xw|4=@Cd#tHuFlFvFH5J6dYO{M7d|"
    b"u?(}#0`6ASKY7h!N&#-Q#Q|P~ck&}VYBU;a;WzloNsC9AYT%K>J78QKKm%<Id(f$RbH88+W;1()J8k@@l{X5QF)@l}Q;cF?jiR2j"
    b"Frr@RaeI3ocJ>qhAspG>ZkL}I4BYHho0N9=&t5IJc)llW7Em2#5Mx)?8|E5OFcuBNa>8XH?l+n{G#Ee_F@`cC+8z#!zEChTW~A$l"
    b"ERq5UJS4Cu_bc1anU!P^&^m^k+@XzC->*R1>UX2jgpCbPtu5=ZY?RCTmJ-rD#|=S2#|UAb1C|x+vGfoct#q)k+~6}wzw4wG1QOKF"
    b"?F$?O0=M?t$-YeYu0=oB?#B{RJ;MCPZjP%n`hz!Hm^7Ek71B6_-pFn*<l7!4j>nIbQiQs<UsHr+{r)XAutW7dCfmFv5N)v4Jpj>S"
    b"tO1IR6ND&Q&z~jO0&2sF&|J;7?8sh@JAJAj?Ooj5n3-&^nel<9Q!EQ&;-X~{)~<=0O`t~2z48^6&r(?si*dw&dRtb6SSSD>g62@i"
    b"8?E@w`r;$4_-J);GIPaqH#;WO05RQ$W!MKOTrhXjB5O&sJ%Vynk=x2H(2ZXDW?ku#UV5~uG$JALHn`kR`SJYJBJs?W+BFy$La*;s"
    b"6wiaxRj+4zk|0Qwo=_e~>d|Q3v?IHe?W1?=&SpMZdD7O-ybl+*WJ_1yYe*nOj(Kwc+Uidmg3z}1^7e^r>Q6|^Xcci}+&}?hnYHQ%"
    b"w3;`cR;zKqT*#_gclTGoFkM%~mzVYAYlFfx@M0Kski!DB=P6smJ_~Cy)=s`gpM}eQY4M>t{7~dE{R#2a7r|ocmsEb8U;p;c(z$t$"
    b"%oT;uKqg@LQY0qC;7}a0#7+xDet73EqNkD#q`LOFzf((>03=3P1<ns-Pxf|exq{p>@=K$e&QbT`tJHhGc0$kKlKtXMNVgn#VRIAu"
    b")+MG0t=BTL;d}`Tk@7d!vJ{lk70BAHqjbUPS(BnsZWMJiHC7RQ3*ILl&N1=U;a~k3`;i$%)%@qiSXb_*>=?MB1k3U{B`CM}_kmXo"
    b"LzQ5Q+}tvWng7TK*57w9X<EKejINb_j#Rt=Du7e*!_r^+)xY4s>B(@W;f-?}#Ap?ZhI!ZN*KWLE8}Iy13g2{AzT~_|@GuYn;-g7%"
    b"{^B{9ntbfsEQ56SMli<?X79CMedRx$qbK*5wurLgkbVU)wqw6cZwCyB7kVMo`})KI(Y`nAIbZirkIuf9wZ}ft`|v4M&z+!xvn}Hi"
    b"JM-n;+;Q=$CbwWcDT(gA>A3~ua|o*)ywq~1naSr{K<6%JH#iZdyvCYiKTN+ww+_31`sNI;$t0O!e+f>zJpTC09muC2f3d!>&JSN("
    b"UVv`r2iEIgF<H(Yi4uK5!H)0^6g#laFOSb*53@7&%ains8cn`F>s}l==ND(_G0=G)TW`MBe*xT%^y%)s?;rI}4|^R_u~0}qXxV%6"
    b"rhbgck3Rkq1*itVG%~Z<GNy#G2K<T!Jxx-mS6_E8PO(><`bVaiCaWw&AQ&4C^z`i1>V5O^=flfk_w{j47=yEa&KJ_@2&494f>=qC"
    b"rvc23yHqrL<*bN0BI?uu(EKAyWgdYAQkhB4`)5f2Yz}fEg7j6ae&f&*DO9#m7lBDxEKJHGLiS}SztIJ#T@#5O@bY&#3t;cl5DzSo"
    b"L7{^|M=RFw-C(!5(}Z6Q_;r4GQr~OiyOs-mpwt8S!-J{8Yxco;-x>^eYrxjW%Msmcujqxk<(`I~JGH{4C47;VzV&W6JRbm5TA6!X"
    b"{Rz(T+>J0Dd&T<Ry>o+@{i+Smt(<0dU{r|dA(}ZZp!foZ3&7vB;myhZSJr*43UVF@L|+9VJio)jcw>I&&VE?B=)5qRhWyRe<35n0"
    b"SZJu(9RUsf9~UCx5Ayeuo6hTt{@ZuMiuK^*1!~8hVOlV}x_<HE1C0MB&R!$}i*Zb_b*LQ%4JR`{y|PC)7(N7=nA{Y{oteNf-7yYn"
    b"?40aQS?h*2ve9y}2xsY`A;VIERhmxmDuKFk-aUo=`dS-k?r2^!Jaae#97jp*7+^;?YsY2rL622X6ATdS&ztR?cALTj(K|d4<-3R5"
    b"HL;Q+e;W9c4q93uTQeGWVEI^C+_BNKys@fwc9wDV?GawwqeF)~e(a$50AHRu`{q>3Q!T|mvJWl#i+rfQK^3693rVwPT(FAi+R^iA"
    b"+Og4OiJEM*M3W^{*z9YBk!D{9&QNl|Q%Q!7z7riAjfK)%PV5D-rt-A0QPo<p<PH$i!LVH5rg3T?)_{85Jw3E2jz#a-0!H}XEIO-R"
    b"_lIvTPrsov3fN`kpe=dmN1TKG{1rR79QKYj=*}D_vtWt<*G3J$u_q@Q^#C-{yJmHL-q?Ubn^?8Wp`h3lHXcBKx$GYI-}FEJY@Kw6"
    b"AAi2+_m1s!tFSxHF1n|0dpSeQBICXqtr)JrK<Y*q!p6%-G}_*Bh!U6TS`sBuc{TF2(<>~<i>M5J`+xq=|N5US>+s!Kf6%{BYbm)f"
    b"SeX!=FYufwXE0H;#u}CM(VuPV*Z<=`Y1q;`wT}C5Pt#4Yf91-y_SQFrX&Nael2tnH9S$!qdgW9*lEvS+C1MoyrBbcQ)k>9J1$aLb"
    b"Xo}cS&z;@7F*kBZ-%IoY&WvEZxa~CR=-^L>8LF=oniNw<<8uo&r&xP&3*7JwgXX2>P`w|8187!^NH1DN4sn!)BoaA>z<OcrCf-Q!"
    b"e}uUgKom9{L*^4M7l<*iLw81vb`yPl#AN06kWt0zn3yAG**-t}x_4ony?G<CWf9)oOnsITKB0?5G1@!LW~-4AeY9?@qwSLiCdsP1"
    b"f<P-g?_M5Wp6a_6&pw05Zr16924jFpcP_%FH5+OCkUh#$SAiTEij(g0oBrXuK1}lAyY9u?k3U1bJ<;WIA<!L-Xaaw`!O0Az@+o6m"
    b"9?R_&gam4%DKs#sLI?D3f=5je5zLQHzTTwO5C=tLuT|gKw^x(PM!IPXzVGL*Hg|>&<BvZNd;Qa)Smz7vC@loG4#iM0Q{1XJ_EA0)"
    b"($fJ6YDXV`KIvXu(DK11=JT)!a?wQ8)5wMQ+$%cMo%_+p{~J|QF`KiJDS$3oaBmoyia_V_1*+^gaBpT|ya>E_10>T*uR%6gt=%GI"
    b")1V*)>Rt|dz*b%K&SA!TDLRC6I(L_t6lG&vE5!12!vl&}FN60k{5dB^!$$x3<|v$^-XK|~{5@Mdxp?0L`IsZj$yO=*^^<cK-TTeP"
    b"AKzy0oAa}ap*6hdCQbT}=%P+bNx^J?Ppe~pw7kjPGO5Kq>|l073@2WziA`P8<N3wKTSseS6;Hil7G7WUx?h3ppm59Q;U@~=Pnd(9"
    b"^c-k`Gw&rcJy>9lp!aUX##$Xa-BGO)<sas1J^X5R9%Tan8(@sVPELF2^Obpzy2PcLTW?YZc1;}t)9yzLO?(#O`|2Kk5?*8~qoTHC"
    b"zq%m3z?WpbNO8O<RQ5s9vXsgiZS;Jh#a>4ixu8xFM<F?s0p_E=f#XJ`q~z2naD;kO3^OYk?c_*CST|?3)^sH!#Vo?P-UEb^$Lm9}"
    b"9OD0!&*m#`Xb#)r<Ijh1Zd#|kGwUt<Cww&!b#le_^(p{@+U*U{vd#MVzvGpf*z2u>rqyoILw2X$FXp*Yz&QxNE|RF3ut&nHjFG;L"
    b"`cNUBKr3rG&m3_C<s13b&@Z)WJNxa7dY8@m3@rj9in+q+=`t=wG(bX1;gC6q4sd=;xU-D5#HfS1YIg=lG}c2CwU(&QSb=n)R!9Cs"
    b"i7P9?A=M#UlRc%K5LklCOMDM6ET3l9QICxv`5`K{k1mO8>z}^w50On<w-~wvAo@IROm->KqR?s_!Z8s}-I!T+snytYQd;enm=?qh"
    b"H81=1Mx(xJUPP2r&!rpC+yzs!)xtEsJYSk5_uC{(C77C1lbwo!J<hwt#v|q9FTSY(m*%Uum|uXb5(RgZ8WsnLix*BNffxAGDbx!%"
    b"Rm<!?SbY4YY7HYd5Vs<DgR)Kjiw6|f@Q0;4C2f7RV9bhBuUKf|4UCT>j+)R1Yn0K<Nt(7-QNd8vcozZ2Q{ho}a%KPrd0;j7T11lC"
    b"EufeSVBWWNDur6(iNIca)Ah3JJJsE0%lh!{uK;alzuK-@@U_H|h|9$sjo#y|4l*eljQvf{phP<-DPdE$eL*mJk}dB5J%f=diNTcT"
    b"?hQs^=44p87#35mY&*N#VK(qm=-tPE9`;t9DB1N*pTZQyJvr~GLBZEF+KpY-);B6jg&!|xAIPgi2zYX4Y6eX6yi8vqd1J@rR#`_2"
    b"59FrK-GKF`rtUX7w+@jeSa=s`+z5Rx4IKz;kXm_tTcbqBGNb>%{U2?12_TT`q<4Bb5I3|EyUs4Hle43b|K*sFtG+REHS#!BiYz@1"
    b"V!`bl!?#iRD4G|{gyN>__4>FmHn{1Hh($~eCk8{&XtZ~C_E{o<clw3Z=M(yDcyQz?Rplj?d9$?<xE%aILwCMbix*EAVI7G5rpZTG"
    b"*yJ%{Jo7wqqLyGa%U)PZ$QDQ85@e(;zHr>CCw3rIa!hZ%Y1RxQ1L&1Nf&umV%M_qI5GKz4`k((->(~GMU#*#YAKWZKWDy68CC}n;"
    b"c^?HBnU2EB5x1D)hqK5_CZh#My=wP=fp-5l^v#E3SZnv=&)%&&$4gm^H!Po?TX%TXEq}h*5qIV4K^w2gSM^OhtI&?e1#W2lU6PWR"
    b"5@x;L*6Fi=wB}Y5oeK0z0Ha#*`9<bTzH1ySvTB}mCCe9zSnVSAOH{<mAmEWtyT{hiuYdcOE`0fRu##}Ckh6q#LxbI;{RL}1MQe(i"
    b"l#U0Utk7(v#VsgJ4kw>5H&p(Uwk-mL)8WP!1b2wMvxJnRw6H(-#(v%3j2aebHqwNUspAIlvczz|tgv>UxmMT+A;nA}rFX|32QlS?"
    b"FeetIh)`ZB59s^IjkIw~TZq&gRmn>z2hxTNT?*RfN{M0^iKXZhcSUwR>09hCit8`j8z+GwjdhIk&)xTS$CDM~NWl;WUK)(t3xQ$)"
    b"y^D*p3lqXchHEdbe)g4Fci8J{+hl^dGd9s%al!SP{G7XPra24%W0_PNjjitGks#$KXzc`yl=%7P_~U;$d<Rm|w$(cwUVQu+_5B}z"
    b"K77|bUoW_Qno3Ca2$KQ5?_CV~XQwOg+cfhSH09!nBCi4r@)^fTiUMkBf#C%^Xsqp{nOt=iK46-!MKr;mCHwiigXbp)&j)(%(Dc{7"
    b"`jP7XbZuSzNZ{eykD`H}zMI+U!6ZhoGWDD0Zz}?UXNsb`BpUbSI8>+1YBSHSwwhS+dV^gk$d0frE5=!-jTj!3h?SUDjkE+aUnBsv"
    b"RQ_$F{@8z{>RWXW5P-w!+f}=4xXR;XC`eygJ3D#9*T7;rIXI>PWhpY+?oKt&f>D-^eV<3L34O{EWQAOuf5?%RXO91f=AD5ue1qQ@"
    b"*h_doS1h_H!IEjOWimKa<O7al0mpiKiE5D_1)!?qU<6{v`3as8%%2Q<!i*(w$|8*7Xu-lDWl>)6(jcB(IDlTQu%tkhjW#ic!Gt&j"
    b"sEN&WRf*X{y}7gB^6dO>DXWN8RtQPY4Bgpj5zJ53t+DL3*RJn03cHzaETLayr+Y~^;)62~Plvrzq-;g7&8zcGdJKFIEr+qK&^=s-"
    b"Ztg3*IHBHRG>CU+7fG*FG4ha<SL4-Nce-$Zvx~#o3P`Vy&;D`=GB;h|$@G>A#@x#XE?qHHg3pvwL<eJ?-G%mwhVh2~%o==qI(!FH"
    b"*Z<39uV5e>w1s98b2nN9Kp<B%iS`!46!^S*G3@t_(MaqNxc9+tZ#%~HZ<ttfMZ=WTuzNV{ze!LCr#COtmcS{h(o=>I-M4F|XGQD1"
    b"<2T#ydf!kSu~p+W#}*)o>kWpEio^d^|MY0Es-07dj0<$wX>V7ff??<ZEDHYaUJl;@(?T|qsZ%<!_ek$l<a!Jf67=v=O=TS`CK!@d"
    b"m;zuC^i|S`b#8$a!45DdRg77q#ED{S*VuN-_4Y1CFF9N7F~O%j9~(F1@+rGOWXOoNDJ#hjG^2>KG{?p{{hx=H7SJa}6Rr;0JJ(hL"
    b"!Jw7P0#(>!<?Im|8c85Q*{Ghm=ua&n%n(U~aLTRhlT^2>#S(Tayi`bYio)P*M4@!@+c6!L3^Wv(>ar!~k$)eAOOXjM*M%#GS<EZe"
    b"$;9G8_jdulIGMOHR)X<G&iHd*ptoAK)dc86!R|}j2*NU^E=BOOA`!RjK_%PKN=_H$Bz$5wm0|EXP@BV#KOgnT&`nue=O8R*sNBrI"
    b"QB~0#RM<ad0)&(kWRUg^_d5llC4%)u;tV>EKK|l;{AG+6Z$Nz(?lLmmU$XNjF+1N;a5aYHqg?4XEJr!B!}M5FylL~pO8uUFW}^9z"
    b"Hr;-LjOf`1Y;s{UAwHnnD;%7f_zHDS_!86`_D{utd9N^`SWzl}<E+L;W`D$iRnpm@GVP#3oYXwt00`=H5s{4B-vbbD0GXDAW}JQd"
    b"<1cjCJ9goinPP&+89IG+2MPYsgvfj0JnF4mDyNc&q;eiIhW(MwkBZ#q+Qp_x{%4<kb{x863scXDj5@^jz2-a|C>t^oU`CFI+i)sI"
    b"FFXfT7$^J~d06nnUeA<t343v0-<PasX-&E*@kiUzBurYRvjL^ssaWq(a1`H@4B3?C1<K~j*@<+@F<xm#$oCD{m}N|^ox}qGrvgCA"
    b"c`H}oP>rFP=1cRj<~)t(bCQ}mznFBAHdyq6qU*h-|2z3p|1L-L!X2Mu?JdQS{9`CtVbVVmfCH<E9*bUV?GXTfAu}_HluI$3DP-wt"
    b")gJ4$+Fri9sPveXezAvVC+EjKWEY_pI-*vq@MY)Cn>Qk)FF+M8#pq(|E@9`)nAlLlOYete5U=#rlp;T;#Eks!!zEv8VEPYfeS&_t"
    b"QS|ZO7nsx)D8LfLQtVM{zunF#ApaiD)wv<<a?BR91ZUu5mM++)fE&oBZRxqJ&kw(VRdZ(_EN|*#OtWBN5Shq*kV-<+_>;n-k-{^W"
    b"momx%sFp($Hj9K%uu4Qc#2V1KvYgMO;LhMg(i0`0Wk{van?g5HQwo?b5<J2KXqJu<BX?x&F)cXp<X~d5gfy1yCH%hiA7yIyise^t"
    b"syTRqADRB0b)L{NTFsTy-BhX<qG_=<e~tj4^4V|FLBLwt7SrHn23Q>~IXR{BJ{HF_rGf_}XL}+`q>!^S2SfsT)04nh$KQPp6rz)y"
    b"luE8!elAjV-*-=kmbp1J&6Awv)jKlntdJw~rIl%jdpRc)C3W6J(~+f}>_~9{#L!#LbQ?N0Hp|^G8L4!oqAs6alfybKC%ZTRhIx3g"
    b"fr#bayCgoqo{jz0J;)wr`X&%hSF9>_1@Wn5OHYzwrGU@~STD1>QQMk(`I^TK=zT(>4QG=7kI(_lm^kNagy*t5oi6V<poE4TpSmdK"
    b"j{HQlN$3G|4l@_Vv4{g=B2tl#XqEJtq4s+JNiCH+ZSv8GdM5VGK|%`*#aQP#W$!Gl(14}LnIN1A51mUmS4@_in~(ph_31$B=8TS*"
    b"#Pshd`=lJ0HdA!{4vc2<q7yiwN!~_I6iyUj^EF$C)u~&PoOTOj%ba(Z;4|_mNhe_Roj62eU@ARU(?>oDhL}DWqauy1f9M~6LQk@r"
    b"k6T2J`i8O%W2%toE|>-Az+=(*GX^AC!&xbJG>dD0`~@&)#?=ciUvk*BRj9QNz1E{x+I8&jj$`DwCUFep0E*zFk;^rQSdzk+zK#P7"
    b"GE>E<SMEJfF!@?UC+V=Jp2AOb63Z$YDTfG>u`ROalqIGJi3x~v!2h7Nqh0+zrXcUw65a#HovV^PB!K@gIHMuH;4<aw4F4{>mltBZ"
    b"n5*WiZ7DAxqEJ#IR<85QjCuwiUfClIbLS+<kvqECMs5v}*nk5>U&}U))i>&q1|&(*OsQzudjjX6I$qw*;}Qc$H#JmtqIEaSCdkQ-"
    b"8+$<@EJ!i#{dYLC(C2U*%x*gNaxvN3%hOD0GV)NZr9Ts4kkBBLk2o_yHhxxUU^dpeFdk8xMVz+UUxqj6W}E9zEAKb6J4$$=9_R#G"
    b"NZO`)h;$JI)t_3WH|_H3t(KMUI1@6D1t-e^X(t4#YLsFPDi^ZT^WG;AG~F4=kuz75!Okdr#6A7w$FmSq6D|B@Bvq%l7o#F;WxEet"
    b"1n^-ne(pi1Q>((btx|XH!gOpks<kpK%zPQd*7?(U-})bP+aMj%p$`WNH@u7&7M#Hr5-btGiu1}LMt}STt%oq4RE4sC!^w#^yq1Rv"
    b"<Jfm5PlPn*Iz4etz~e}1&P;wBGp3;^Dy|kp2IHx9AImj@^Jek!-(cJpl$yf6(61jD5i}gYkouj?RGKLUhT`RwWX1(_13j>unIBT-"
    b"cQGQ5y6cy)m5LZ%hsK;4bUCa4rFb#v{Zn`tU?Px}N5SE37{mdw>M4Er(lU=Fy2%-Zk-I=a{*zt5jAP=B-V~n{qrk|o_Q@YIWhJd6"
    b"BP0cn!&o&Xn9Mm-gR(f30`GS=C3YY%g@9WnZCXSNFvGvIg%hbT!Kp_RhL;$)EttUW^R4Qw|0s`NXbpb-&en!_v5HX%MG(c90l!Ee"
    b"-TB8hqdwgWNE}K|!VCgSg>{Z5vAb9RZK749Ab6OL9KiyYDJ?l*I=-;Rq0jehf)JAdMEAr{EUx6&N;a+#CNY~YarP?aK~r9<j1aOe"
    b"M@*C*OKlOMk{BcToC!O29u^GnH!^pH``Hvwd2gR^v#L#`f_N?h!vSMjLU&5)F0h>1(8hL6?X3QxzK=cueSSOVho-P5hm}4w=VZ`E"
    b"YE=hg0a{;LC*5zHH(xuiza91lMY_vGPA*YoD?G*AIHp_cX>bQjoV9121Yv5uWLVfaoC|>VoRK6|WHt$PRuwIt5cjJjojJr01^$?}"
    b"0)fk6@6y*l$XCsiqi9tPbsgkH_qTum(_mEPXQDME8{^;x2+CUBc<=o1FJj0zM~KeIT4vDc3vnaUv0viouWWA6zAkD&?k8wqP;V1("
    b"VEX2fzXTx^HqLwrEG@QPZ&S$D?ZhwF@XC#|n&VQkvK31)xnKEDpT^?i9+KnMc-)sc9BzsN@-Zv%6>Yp1E{5Kw>vBEWTN>9t#W2PL"
    b"xjz`QQQ7MKp-TR?eIie6q2_-hg6+o3IYqGr=J4acuGuql_X%eRuTNE93U?1<CX`L#t^iVuy%+&r%rq%Q1fV~4)Z+v#HyrG-FA1CF"
    b"QZV-$Kmy7T3QXlMz)iC1lN`tWg_ZnD6OD<SgR6r!B~lwv_Pg&MYxVCQ>unoVvvS}a>&@5oM#BNbb9h(f#PmnXUXheW@Hr0hnphK6"
    b"860mxPFkVT5^A4uEwuB|z={~XP7F+^-{Bs;z3e-~{z>n`860+xdj(K4*Wk)pbai<e$Ru0?RHKIqnTm&3q*FFw7u{ad8F_fz9Sr(-"
    b"RtonMyvpvs?tQ}-*rr>I0ap{zsj|BqC&7QK)_D}(MD87&^%OQ5r8*2lP*GRes2r=V)Q*`=C3jC4RPk&kZ?ApiKa6+>C*-Y(D#V$E"
    b"`m$;YUq#v(fw3)tv4D`@)$A-XIu%^Ej*f+Nwyj3Kl)VwM6srq%HpGt3hPd$wR&IK=V*9M5J4FbEX9=Q@JSE5eec<`_^-J5@Ru4Hh"
    b"vV2u!7nQg41pn~j(86}Z=nl_i<^efbFDhIgD`<indJBIM+s{jSlO*tpw7%CB{S6)$aF(y?fw0ap8Ab|6F7N{R1}zvh;v=5q0_*)s"
    b"B88%HhKl9B5oVGwnMKST^5}rH`6-Br^a};lRRr{R;n5n>^!K8Tt7#r;@_79d#pz4S-b$Xw%gH2o6!E$@qJa}r_P2f{K%a>QKD+*D"
    b"OFUuF@BpvuE>L#aT73NX1*UA2jD*DR*xrO53S%Ly^SR7vZsmyxuuqsQIw*QUy8^q(n+api@QqBz`cX~)PdPorl&V@k9J1DP0Aup_"
    b"lAM{81M)(k?eRPWEJYUV*T4M>bLvX8qZ0@A&;$-0f97Rx7VuM?A}!0U_mTa-iRj`|on*MJrE!!;uY`V*_BR^<vqqZCpge!E5Za}c"
    b"t7j%S5IGIzQHb~cnl2QHg)l9FmP?~xfms0DJ6^G0fBsj>YyjIbt?D&aB0=*%k?Tr5?b=e@Kg{Y9qeTnamtvR#U<`v8jnc-jBJMo;"
    b"_}^mdo)pgq7H6D^EqN<VoZ~o{@CpGl%yX2p|8mHn#@N%Ak@iJo=uf(#oJ32%fno_ViVO(hJrXZ;4|kvmIy5#pZBurY#_J5l70Q|4"
    b"K@&ff!2Th$Q)=wc=}1530c-C;Hk*0AL;k6scB)$nt}u6$){Y%v?Wm-0b-F4soRe}on-Dx@)1f+xd)J$~v~`Pz0=!Fl|7(%9aC;_{"
    b"Vxz<SyT{!L?AaXT{mo}?S|dYf3_qHUPvr$rd-(r1v}9$qL`o7iihV##q!1@JLlCxl6_SAYhOzc2&O{1``PuaWh%7$=KFFiozd;HY"
    b"<0&b>Z$$KwX6qMA$!&R}B1(=wLRKwdjppdEi9b%ho&#Oa7cxT+v`;4x0<NG+s3NWa!ezqJR>?l|-uDtUy|n4gyTM&);him&Z{=-Z"
    b")@By4EA2rPydrz>?3zg`)tv^oz|8r}^Uw=XPXw#O=OF1&#Hr`!B^XkmH?#RDFlnY$&9T<~qn!^FM~j?}*dCjkoTl$bI7>s$4f&0~"
    b"(48(tL5D8~pdX}HO#F4t_tgj7i;n*o#0wyfc^XHvJP_rqF@>R|=Yk^CO*p56fV=%{1z?P6L0?jEWahv_l`cu1AH0tbF<oKc0S~nm"
    b"`%z#p{Q^RgDzLRzdu;9RWQ)jLfh|ms-Q2Hb3am&LDEk??0K=E2@Tsw?2+<UuNO|53co14*4h$BxNpQEv4yJNQ(%lpV%2G|f4HoZ~"
    b"qh$7om6V#Niq!`+@X#!fp5vvBU@l|b56_RQ_UcSC>wB9H=Q5R{`$QZ%+2bUNmKMl4E)FYKe9@Vk?I<VeTRn+%RBx_;w<f~dbhJ7="
    b"l$sHviW#hgRjQcZ?X-J>F=$9VA;mVn71wL4&LCwh=~4d4SGyoYw^BT!YS}Pf)OCI;tfE{QGe9>rpkn*bYKe3hT7=V9D=+$#84`6Z"
    b">Sz<@3I}m5#E^zJ<^~mIbE6EIXsL%vWcyNbd(Y5C8ZyRwV*G(^!{-`ja`R_+uto8&fBV03&n`9wu|)znWTE_pcbnYoh!<v8#^J*Z"
    b"S<!S~V6I{xWAp+NU;;0R2iapCZ&|r?&Y`Z2Xkb`LX$BxUyjhNwj<}zO?x3d*H)w>*(Ym87BQJVnvIjhscUz)+s?~iw4e!{WWVr|<"
    b"l&3fAn+{@_zM^?4^hqlh&(!{8VBER0CD7KfkKw`SwEq!Dlh*SXcpz8SPE3R3BY8xs%R`!)G@%zE@&uYAujMW91~f+70=#;QF&Ugh"
    b"=HHfMApx$BIZE!eFruUEcEt!kvp#T^7$qG9(^39QMaTGyDx|ikcHzns%lr`AT*;_M8d_n=hcNnpI+0E7_$hmAb-rAbge{jHVk~wE"
    b"9fZqVqx&R8(n_2AEObf`OL6uDyQmT6Tf8F$a$X(Mx6%SvVbS3s!CJWJ;mv{V*rm*vq9luJnxo8&{^2$NQ5^wg`_287M*u7Yau6MT"
    b"IM63&7CyK^nro!4NY-y79yU`QaGXSC0Y-PS=PTYE4mVHBCvXdud$6ACRC`J2s~<lTmX|`M`56MkDbaoSK4aUx&&uri^V!A6Ut-@~"
    b"e)f~~BNjzH_K!SqdD>vnLmFv*$5iLcox(&8gcs~z#BFNA2e+7`3?Z$H40ltKW~!Bp1>%ZXk_L^GD484T@SprT?!@nm!f+}&MdyYc"
    b"W9+cRKG!ang)c)=1PD9`*1#Zl;27V@rgJx!?d&Ud$AZ>`4;HHv3MW<A4Wo-oB^{Us)5CV~d7?k};rBLq!xTak1H7_%iR|l&d?1IC"
    b"Jehm&V--s)D^7fB-N}MT-XXA@wZ@P11cPZ=gI`9Nh5q~A#am2btc9i~b>92#asTM!&&n9aTrijH{tLR2Y2^X~4^9u1u`V#FsGsVe"
    b"bPp@medGo#J;}VvUs&CvL(LS3{j~E`N(qvqGF&oZ`Qu-|`{>+Con$Kt%lLnoGS!Uhm;T^sk4K)Mt6^kaZ6Ft17s8vMw=uG3u(b(x"
    b"@t8zcO`#-fK$I$8D21dyMFb0ID*8uL=gL1>iP2OUFL&l4-kek|X`D<(>bj{-lr~i`+B12#M4>=P<S`%5JRA9FGll#~885Pq52tx8"
    b"Mk$sqe}eH=1l4+p@t0cUO>X#d_)h6Tg`Jnsi;fdvIh%ywOxx$0UHik&q(eg!rmWK_a!!@eb0Ry*g!(WUsIaxm+V%ag^p}3McQ;?8"
    b"O+?)|;TEY=oTz?xCoiMD;*bm<y8^eAVxPHH`q52P{W)ekG61CY>)-xax{i<iSokl*?BTNzft65Y!-~-$Ced`Gut|Ejq7{*nQof-w"
    b"j74Gw85c>As1Q#(+H5GfnX_u>ZPj};R)UxB!gz6#_4E6ruxI*0{bnN$zDZJnm`Zo<2N{<wjK>_CZB=zN4Gw1Cqjib`;<y=`NWD&i"
    b"RGBF<*N<%l)Z!haV{sYblh_0e1MQy;j`FVQaweA8M?8<98L|j3p5Toxz07OKq~B;_%u!Qj3x9^(F5T@Tv!HB?Dw@YG;U4<hz#+Wy"
    b"wn<_5YxGtkGexefg&XLe5Iz&QkN<7qlY<lb=K-!qzDM)9#9Zu~+%)CNo%kun++sJlym|hkqBL!?{3`;1uIid*q-us<bNE#H4Q8js"
    b"6Q0wFPuuA07f9GDtY)-KdXY7t$WBCYS5~bDUQd5YPxub}(^_9O&-lr@S6t38qz*bBk1ZmO!li&bYzw)M>?LV&yOGbn6;zyLN`I^("
    b"7F2RTrJwQb>Kb;|IIh_*K$>L0xy+W9-}KL^H#0JXO8H6Tv6a8)O48`vx*J<na07a54tW(PP<+>Ez*%>ln=E98G05*XinOFsPzaqH"
    b"!$W>#HrF3bf~ti_#_=WO%<hl;M`=d@4}K!~HoNPf(sB3oMrMfGiAHf`UQ(ZO!o$eVCShXa=l2{SIW}!DE7D8)K(eAS8rhL5o|(@j"
    b"S{;(7s212r*h}PI=~MW8N*Ym1X@LJOp+k&HDgItDlbj=|P+li$)iJhLL0Ig9SP)bkL|Ig-%|vVo$@x{1qsMTTqeji88p-IoqN?!{"
    b"h5jgfz%E2+UQue+a#*oDH~s)qU$<Vp!qRydR6=$X`PL~F{wGWRj_`Nc`ZED3KqAzK0{mvfdXWnsKOzAwyZuPuDCEXhRR4hfeOYf`"
    b"mtjpXN?r-h*H&}a2A+ij!r9-|ESuu5nw{mo32`z%+aYD+Sk*i<EPBvvd`b_ZO?!|+J5%>Unvu!k;8nf-|2Fq+%WWgcg75tmnCb9<"
    b"Y(WwLk`g7GjzdwD#5N_$B;}i0g8)HLgvFZ)QkLA)5&IPzv43#R`#$XZ{K@%}&CDtQ1)#u--Ltcf=#~Uj6{<3`vNE&s@`s}QPP0vF"
    b"_+nP4XdH5E$dbM@KBwj|Ni0ib2rLyhwLRy7B1u<SzEmtS$g*3|PELOhE8$VSTq=n-T`Z<p3pVJAW`az`h7|!!c&-KGi6!|~^zX^~"
    b"vuUgtVnvQ->7-Pw0vTj)LZ+jxcjlB$POUPBHsGoN)8$+~PPQsfaXaWDG0Rrwku%UKqgluuqJFSJQ@%j4DQ8j5fB(<_6P#R|fH9f?"
    b"6$buO=79SIhlGuC_=oa)G$6S=<nTjz$-dce&%hB^8GF3&4GoKT?jVdw`|lbVC>I*WET%Bn+8(qavCP{hjj?!4s@+-_KU?cnVk<=T"
    b"Z>zm&-yWOh-FI)z-n#BvZ%dxXNKtkbp_Iz^&X3|?umUj48aJITl4C`3MpQvDD71t1-{aCoV2q6rm*L96P)A||a{8Qz$1P<KnXjKf"
    b"(QHb$`dzwJAUYvvFrl<etP0<4V>-o>dm<<@NN*k4Wwg$qvJ|d_vY8neOV+&E4)Ah@Ei0`O*Z`?ewS{^kmW^tY5|n9Ai$~~lUu<{s"
    b"IDN)nFneF4Wf|y#E6>3g84$9~+t$pTV~CYS<(cD-1+g~?>@zPCE$|VF5FLyoK!vp>C58Q}rU1u=fd&-tkY&MT$BCPEb(Vt+Eyoy3"
    b"WY6vKKmT(vcPV@aBX|CD<VJM}lGlm^ws1l$FcQ;JKe)16ptMqT)~t3el*U!J-ac($jzMyePMQb;LncMn&xZJaw9n3l&p!Qv>J?c$"
    b"SK9j}w_&vEV3889r5{kV9^B{beMFD;cpWq5sj&!rhVy|(2lif>7X%}<A}vZBQ&Vz_hdtZ|&stD>GoP0YhDi+<&oggwuh>fDE3b?("
    b"xfPoQ`5)jW+z+k{7xU>TQnz5GK-KK?@Voy!7H3Frfi})cvW#Wvsx4CAaFu4JO2<8rjVmt?u+7+EZk(GL66)#nE7|m$%ymp{^HQ7v"
    b"UxMG>Tw8VA(8Pg!$DX;ANr!e9{*T7FPI9m`PFI)zO1H<^(oEq4>G8kIPMrao5WMV|qI2a|onbr&fZ(o@OTJ_d5J3Y?&+i!d7sZvk"
    b"QthySQ4n2}bNDY&&_dmTqu~4moiXgOhrm|b_838}c4nxD0f)L>F-O@kxk1E)gh;lucO;Ix%;PY9^Z|Z1I`#PVI4jc1@AvVrd-QC6"
    b"`Z3ESj<>N`8OzZ*U1H8S)Q{)3<4os$ieeFBjG_d-(hvO^z}zG=HZ#uAJg78x7=9B@6bmG99bcYVbQQ}1j*ulqj;D`qPE>%HhXn6P"
    b"Ok`zOSx?&AalVtFhu$+8v4k(NX3XxgYh>%nb|0P5b3GY_F&$MQB~_GKn1t^3H<2p_Jo$k#{OA8(&=E_c{()BKjg-`I)T~V!2a|*w"
    b"OQU;|lAIJ>oQbb6H8A(rO*Utnm1L*8df-zN$D759xCS4N#VcpiS&FX#K-Y0!MaN{SMqYWLtY*P*USa57z=0$Ah^Kic_DeNp+<9+m"
    b"V@>RT9TQ$9f+e<UBz(ojN=W0W`{usq&qnsM<$x}moOG<=|9iuC_*KhyWW}%e368GBbcMJ{dCDX;M?ELOg+DY))3g94Eu0hkg<Vjf"
    b"EoT9Oq@NR;iffE7Y&IKHL?*ht!tXipK17RsF0FTpQ<Z^h>f@as-GznglN!|`NMxWz5%7}MQHQo4xwa(l$^+oyyEHu6^3jK4>ZAQQ"
    b"8V25IN;cerY<nQrUk|5?DJ6r*Q8G2^IiM)rih6y0DGk6N2jyT8`nmUQIvwXs45v%Cr%fcQD{S$aPw+-#<5ZF#$TrkxTH*Mq6VyQ#"
    b"Jiu60OjcyD(>TAXV!0%-8Z!Q4dVD4kCq~by;cX@#9xnh+Z=xcGF(k^XVJ82j#;ji{)o!;AO0IHRSDOF*KmHf`6KP61MNEc=44Q3n"
    b"RKSk7in7mgd@}bW_yT;cdVSq)eMn3f$u-!jtL82rdh@lbfh+Vobb@ZdAXqv9)_T%vb;&VFa;hg$F;E+q=Ugh_T;NzQ_5TR)UhgPI"
    b"Y45O5e7N|wUpm@5&@aC6cj^v;NCwc=6wIsb!YR)TH0*+e%_}OEopQQFh1wZySBEFusQcXqydnALe@(NqgIkNh3MU#&BWAxbi{GHk"
    b"0l$CV0ReK2g-)g>ijgnKtmey!1p|7coKe<wT@f}T6GqE=#M;EzeCh4|COmn?T}i;C37V_p0D?J244%W~1(vG<;Oc4K&$b5HJyy7s"
    b"BQs1UJ{5c3?i$&y>k`Qft2p8o#Q+WEKX^fspfJfx<X@E+ec%YJR?1pth54HO#jSp)(NE(}n?G91g2^76cN=9=jx7!^f9XclkDdLn"
    b"+3X2_A<ITGP?BLHMAIkjdiBk93k#~R#`JdHI{`Rp_*i8ZRx*Is<46~&dP%Ge8&SkKCN*|I$yn!#5`KLXpC3BI<j`ogYH#YNe<~=V"
    b"s*$+zC$h0p&We$!N5><mZdGpN<-SFkaW;6@8QgLPUB_c@%BqT}celHR<BSAf@mYpmI7t6!f$-4x^uKVT;rxWs5=<zOl#}=~P_vd}"
    b"l!#-jb1aHfWB@#7qB#yuzo3}WABpHIa(((;AT&xXlNFZ{n_>X`@YFCY)3opo4}+(ui7J$s4{xP~TI-}u;t{zr3{G&fZbsQmm^ftf"
    b"i+#$miND%Z5?LrH=~EU4rCB>&8Pl>3RpH?k;v`p0pG9Uq15evq_cl=K(g#SyDOZIRW|#1Z+N{)_Gs@h@8nNJzQb|eDO_HY&;EaRd"
    b"6emd~T{j4cAR)f|DHVD?1JA`$7VGNsWdD;??x9%Qtp|#wgl|soNq9sH$S*Wtm<j$*PyU`=T1Qp)K2HNT4a9*p^Z=Rj=lqt{a|W~^"
    b"hRZ0rDtS4^rD5)*yJeM}0Fx;h_$MTz>0rPDsG$FXvRbooc}1^^a(fq&9KB~r#RrpBcAh~pI|LhT55p}d{Tv?ytG;#Ad}^7iquJ#{"
    b"omCr6S|1i-3_{t%iBnt*FEt&cT&widp*tE)1xqzX>1fK>n@r~w!xR=c?9aL59x~78T*(mBcX-LN#|4>SU(zFbVzA#!_&bdo>veE^"
    b"#JXX~pP+r<F+@2HERffyIrVj;(SV6T7fmsWnqnSkROK~D9;YeaFjKiRcZ7^`%HI_IX~6&GSB@TxUDC_3p=f31!Clr^+$hK#8liDM"
    b"%8@G6UqTo45cuNdY({$A7_tQF!0HI|1y4)~Q+F{F=rb4Bh?Lm*kjSW62{LLX2V&Qb@<gbi<%_2w4s+u3Q=G=4?VyTf%(+1b^LzkI"
    b"V=EWykxb|F<qS?$1}YIIgBY15An{TepbDe>T~r`(@1<clNNuWEez{;{1)xy*RG2WrIfP&^_uXS2S5c)709l@=4l|ncJq9bR(&sFK"
    b"<wY@p0-S;jx(l>nQ%!2-frL3O;!u&mYv|hjI0>x<SLt5@tso`v_TajpB`8}$jV*i?&{zurX5NHRAIpxEOEBwoo9^})=xjAmj^lB!"
    b"s}|j)IRO9jDgBPHYPX+WESqs`mGQ;IR@rx-FucHz)5UNxMwd7Bm8}dxCae542x2#aAojn$#=l<e+pkk?%vc)}+o<u8cVt7eZl68p"
    b"udlCKv4Mw+#mqn6-?y>K(1SbQpR&<evlL&V<pepJa`-_Ko^K_Q_(FKTkqFOc5bd}Qy7sUjX(dVsB?2y1(|7IxRV?SD6vgnUCM(Pw"
    b"gpJg_z5P{r!+wx(x^o-(ILIzH?WSToI9P&Y+H`RriM*7|auN1pROI$qiW|N*Q7}M%yy)UuT=h5>==(Cj&N%WJyw%z1LS%bcZCojr"
    b"^{X2JpK)ijao~g&jwN`YVSS~j=Qy~cehI(wi(?};2Y$~tcX6SvHJT0BQD-EnY0Pg<=|mgHJ+_7Kard><CveQu`dRg+*|ln|tFy+r"
    b"0Q@)ZGhIruyH@V4G$Oa01YpH_jHo$bz}qb506mLcP=V6(`yU#G7^eh)nV9^hr(PfYHYu38Vw%O@CT6Mhn@E7X3kgfKi|{vjACO(("
    b"(J%1mmqN0CYGTa70SN8$X^;pM_RotX8eHze+b4LdTwh<Z0ej2AfPf`{B!2868yGpuQHnU_v7~wNeKIy&5d3oLD-tO6CtW|(b^WNo"
    b"eh2x_Fba85z~gmKxxqPSra&8%EsYt^E?cMdrq#M?eq=Hkc7M7x8HJkS_N9vz8w9!G7-y;Y<LQIT4z}3hlW_5X&hG6IXx#UIE?hWR"
    b"Fthb)P#BwmBCsPeyAKuHAp;#R51X*<r9cB6P^j#A{k}U1;36zO2^X~Zi2&(QN;3k;Nz4{OOdU-lq}Aq-G=UPdqNb<VcN7M?1@Ars"
    b"fkGh@A^<kMBk{|TbrQu|l(PHoC=%&!t{Ruu&H5$Y=AEhnWGMWehUVZ?a1TzG3uOq*h*UWY?HvW+!tV%hnqaOj_^gE}x9{Cp6i6WA"
    b"Egn2_X+dP&kET7?@4!Pr7F;}tX~4vzb^#bhW(fMz+@3$<q5F(EZIYi8rV^!UV1;vmm&cG-5u?MS#}Uqoh%-Z*&igsFDyq`)Hb&6q"
    b"B&$uqLEM+9);FA_y^+g!I1A5mGx`*vk3oGXw9aP|8$|=^DU1u@ZpS81wq8A98>5%J-cR?Y9CYDS^OZ`8_Y7YU{lW`f*tBS@qo8Ej"
    b"?Z3#@fveMLqxGbxM=%l$kAKQ~O85c)`d{KlThKuu9<)p2&2SY2U9@|^!rHCNT}&Yx&YWan3B{!739o<PFb2s0USqp0i3%8jgN)$G"
    b"wtGFt>G!i*^?|JPCnJ3*^w<>?e)_g>2N<ED471<Q#w+_Oq7Uh*-EAuLsa@Pg3Z*c@mMF|9-`x2$<CDzDTd9}{;KpDQfEiD1PVK6e"
    b"1-le@nXjldOE6kFSX0Y1^gdE4nZut7K(dmJ5)a3?nMv4Z#&`wSj6jSxLRJ)(Tg(H)Pu|dGjfXgkW|t86*vu3RPbJf(4>Z1*qUS3E"
    b"Q2@*cQYj#MreonUG0(<4q-834KH8324ZTRm)>9#UB8$r^hRcd%WS}$tWn}8~aac-k$&5oFASk4>4dG$+v<5nmH`|k$k$QW$9_IW&"
    b"X}Wnf(~S9+X})DWYdviD^$#-Mm)Ls6B;u0wVypb$@H4nhfV?-s0*P1E+8a^j2EC&;#Tb-^SyMuc1h4?LX#~0yhF3rP)HlHGDg>st"
    b"3`!7`cVsbT{QX$KLGz}eJQXx#;h16X6#g=_CtW)zy;M3U_=lc*DnyIL+$DGyfE`}F0`~KdT;bKL!~8!0w})Epp!DjMsl!8qKa`}}"
    b"#&^^PIvOQxWELXd0B6J6Y)(>^?1lFNNulyFPuuYkw<FCzeOx#sRu=M+09mPsl61O#JcgWUqX+C*bQ0HIk#5MPOIE%JStD<N#}6o-"
    b"XkP-wnTc0;ry|GT3KUam%>;K8k!%D=E@<?iufJ59@0F)wHku6ynz3UXiQ#J*!h<#@AF9aP>i<5xJ1b)Eew;W^Gh*jLj<fQAprHa*"
    b"W3_9b%b(Uex54M`@^aEZRQl*E&G`OcJ{=R6N9ssZMu2!x)&{-y9{#gk-&%NMZ*ngYwy)}~^Loqbwz}1(b=vB7aMFcxkq9~Vve~$*"
    b"(_8bPm>k6@9TtkptDr-*-mxw^AFpcG#V2@*Z%fH8rK7#lQM}8$s0%v2iCZSn<Iz2itpz9f1XEG=sj;qHd{edbl2dyHFPeaPQvJ=C"
    b"_6p3iBF*6@DzKXpX<F6A@uLQyFo9_4Rziigtfx;D-YARgwD7%DlNAY4xQS={$~Z2;X#CD>Rr4Uj29WV!zy+PbAgjk3MIt?qgCb0W"
    b"w4>LOeV1x}bPzOG)-*?tMi50)Cb_gz!t0_aXEDvc=S@(HL~e`%@ZA3D!}|&GY0O;^>_3s1<dnw6Fu9rYhX`s-zCk%<$%Bq5U`Gm1"
    b"9H9gQY|Q#rV0azM5*W@P2wKx7Gx}NSf((fq69Zj_(@`JGN|VS4ax-RA1_5iz6m2GAaqYQ~5;HfQrbOt^aLyEAy9PNi6-3%^i`|t_"
    b"CT?a5;-1%L@_CR1QaMJ`0XfD9Jw?lMl1DX;Cw%$;kJNc!*;W9J^l8H+g}RLYq9F$N+G6hA-@EgSK#|}7&{81|{2RO@lN$&3K-D9X"
    b"<B_b**i#U1@L~CfHbt63f1E&@@v0Bs1JQpyEJYrFPE^ifvVDvy2q;zwR4Ez)R{7|;Ut?P!q-}xp=>@w+2n}8TUebs2s*-8+!haw+"
    b"RAfdu=$HvzG`&GTZiIuD>{<&R{iOnbC7YvUVbw0GZL8h7ybX+`zm$)oUw6uPf2pwBo3hBBszF6b7TjBYDx*OzvLg18Q@77gI;tjv"
    b"y=ayn0hwc_OAEEDkv+o<0M=}gbp7~QX#wqc=&6O}2k|z|_9ng}^itZ)GPwIex$aucR`pZ~${K3IIA4dJGbHN;CAprn3<G0(hMNwS"
    b"jxk?oF{dW(lj|%OXaWnyB0u`*{OMK5BM7sRjcL>6xYvN~y9dR+-a#=)ROVjI7vrY!tn1acPy3G3_|~`_-n_A|PHXnt?&Z@-zxk;="
    b">vta7<NKS3t6$GPblzW7{fGAlmxrz5`FUfy^Y+(bb@H+CvDO(KoS&E{jnl$or`DO&PrDxq4~0SD@bTm0&fwFH-7oLgO2zKmFST*?"
    b"+s<%2tbd#i`-j!0|8Z#6PO4qqIWG)P#_i?%^ZVw&sXZ^g96XiIy~(2XXuf-%p3ll-ySq3#Yc7vIyfF_x>NmqLQ}?U+Zm@sWZ#S!F"
    b"Z_79R`>U_!c>lfYFBgZpd9R;Ojq~Zz+4Sn<%T?*|Xjq<JRIk0W>*nX>;N!*4#n+|NH0I-S@%nUhF+IPyC_c7opFdm-cf2>l%d+{l"
    b"b=W-IZ+peB1@G-m>H2axaX<AR4h~)C=6>8Q{puaG=CzZe{dhAuoxGnK@BGHY;PSKa&A56xZ(dEV9=<sHqfeK^{%m>rWax!X_u4sV"
    b"8t$U_>+tF3{YBx+&bMN(ee|~XZQOdiE*XdV`}^{^fOI)5UY(3D2elpN^5Ns4V0)*F=JVx;kJbIhx7VMH-tee9D10_b=KF%*DH=y_"
    b"dS9yji>H=TySV&VYMp;rbiHByp;t4!i~89?`Lp+{+bfy+bN#f{s(A+u`(69OcMhwcce;<mhWE98c6v6L?fg0@+#Bsri?`qWoiAPE"
    b"qWx~v{IGa8(XWl})yx?e`XBl?y)S)tG@lGUpH}Pcm(#O%<*z5k!KY707oR>(%>C-SzP*1lSkBys^KYli^V#Fo+kVl!?DzH;gZ<9F"
    b")9JtM_xjE9Num30)cXpjkI1ApWPj-IRdK}ZwCVc*<`Xu5ESN6s>%qvr=PqOHmEH5`Av*)%td0&pcJWtX>bxmAo|2b{34Lqj#i4l0"
    b"(HY0Bfrg=*MY4Xz^o$yECSKfv*Aorc3THaBrpue=ey7`N*Hvv5FUyA<kEKw?qt&9DdQ^j5;L+RJb#+}wJLw@^FJ0H$jn-*1qaE2x"
    b"g?1Mi?eMy)NbNe^YP+ie4|jL{;dGINUSvnrgG(h-7}G)Evm+~axWWj#w(}~Bb=cX+SWV)xHhTaO=hYF27Its}LTRme?#z9KqX~Yq"
    b"9rT49x&3=r)w0kj)-s?bcw~8#<#Y)RC-w{hn~n095?mKjPo4N0)95@Pbk<r|U1f)1H3QTK5=hasaVJhFDG%KyvS$G(#AiIhA&yO9"
    b"KE`^47)f%FwJByHjbST-vO+Uru>&050k$Nl5Z&fX2Q(-E4RmD}@LONGgjW~{e!My$0Z6HJ+x$YUpV2YA+hDg6AX>oE7VhX-sh)J|"
    b"fJVFDM=3+mpALHRF{1kqzLj_0x5Ji<Z&p$_AxV(4cI<v6%67*dnt3fz1TMsr{GJE>7b=yUiWel-%@r~1X8qLaG^_7`ZQ@cg$T(b0"
    b"(a6(cTGu;`;EF~{A;Ha#5vP&(MGmV>6v7hcr70717E=c3m_ZjgX)+LK<nzM5x0blwnTcv!=56A#NY1{<@Hr6Mcxw7Sq_^iU$76f`"
    b"oCBRQn$F^h4#f*EW%v<y5uJC+>(`2LK(`_(b8)P(gikUC`D?d&uG|1uQMw<9OkAx0qO?D#S`t74?9lW(m{Yk3L673847a~BHbX{^"
    b"^v<vdjh15+@SO+LM0l)?0OmDiJ@`j*sjt9}I2;U+Nv(oe)Yy>TU<>VvtR008AS$S;Zq7u%Gx)bJvArjqt|~D~@V$G`ktmCPTI>m>"
    b"r*PR=bw}{$4;l<+_qH`(j4bEb8M&72I7?(h*(2J00O17PXW1Pm5#d#<Yh^eoiMIveY?QOQ1^lXe(_t5EvpL976O3h3wG~7okk)d7"
    b"(U?@K2&BK+Xk-m+4^}b4OZW|li@AM8o3PB}2*VUE-coK~<NzPJzf)X9G>ga!els8Vn~D20Bd=V>i>{kZ;zudsWH;*q>c3#Qp@EkO"
    b"z#w-p9Axf}Nn=Kc>@tY3E2LIed3#fBHqIJ=BW)!J#nb@EAANVRoLRl)3jX&p>u40nn8nE?#^&5P*VFiK8g3gNJ$o!;nf(0B@%FD?"
    b"8To%;wmn|l5QK0!tCji;1hYz=l<`@zL3$dx;J~psooz6|cv&ymL`p%zf*Ff*L`Jgp)aY%GO^S?58FS*_JSZo>X|Dbzu0@n`hyG!q"
    b"REV4%hCp5Z5NJ3~97)2F(RD6C0q{MCd22+?W8gRPFJpfLz{;A`Kl=NI-)=0{Ix!&cBcO)-ZH$z;7$ozdH}h}R?nMV7s^0Adep{)_"
    b"GMP(DQOC28NlOZ_Z+q@5CpVps0#o24lQ2ZW59Pja=lk@beH>Gx{va`DqE!@`7Y7GM!2)jGpU$nGJz>hX)M+yl|5Pc#z1JB3qcmzc"
    b"^q_O>yp}T&rG;eb&=l;8PJ$3{z&P$Q`bk<zF~(;1)8;eKpY%cEQIecC8RQ^M;-)Dl%aDK?T|^7e4`M{5p6{BqzTMaKEtj_*CW#hw"
    b"Sc}M6b3}_VYVCTb-c@d{-dwfbUu_?#)|fof`KYipW3u3fUG%#QM9tV`9&gm2I?FNdcB<@CC&lxp%!MBwEGHCW8I0iz@j0tEn6MLP"
    b"&e$j)n3mTky`}HdE_>c^3#Nf?r|F`!7E`vIQj)B%e6Y=jx86g^5t19|J4X24mFL8zldpzein(GZ_tJIk64990x{RFoJEcGOP}d<^"
    b"no-V*AY(l|IPF|3{&cV)fB%qWt6Bzqi0Am@473k3V))RrKmD35Nq^sgURr(P>Q9A!n)D9WA)u7zEQS91PMgr{;Wl60`jh`gX4ZXo"
    b"jR?njX&y#}BSm?f!NvGk(2#5YC_F^+g0e#nz`NlnEIynMqisM{0u5rl0DtCLJcqD_60-&1i#vp^AUzxe?=5qb(KVT+HYJg>R@sfX"
    b"h-^4yQ+wYglabQ7ZeUd*$`Uyp3_QoPNBEGFL57I$GD9djeb!E`TF1IlM$@mF((d5TsLwNX(8=&cQrxQHP*z8O?T#|^?uQx<tpw?D"
    b"<3ol<r<c*6UWN@yoGc8@v5}mjL+?*du^Ok3MK>|XXCe)X5vMDeRx3WOH&U~gP_5`zzZ0V!(dxCPgAwo0lIYc}LqK_CL=GH1ddVtF"
    b"l}d5tGK&G8u~cw2I{uQmP|3G=JXQBlFPOU{?}3sOkr!31vkzF>A-ZIKLJTR3uT$<5m%Xoq&Bw0p#Dq^49W@qL1>)E8Rps8DEYUTC"
    b"Ip$4g6!-w0U3(mOPcMe^>GFOUaE{&AN@$Q3hN26K{rByC(p;cXpr(XQAB<@zxye+yeqIcxlU?8IW43P|4WHkOaRA`BUT)sk=Dy~Q"
    b"$MUiRxg5M=7Pvfjn4bIG8+zUkU8ZB>`d@SY+|lrkUxSSg3@B^t9DDuxb%~h{@e?>Qbmt$#K@!f_ywl$bMxKA)jJ_}8rE-hGm^#o~"
    b"?@*(~8WeK`WOs)EeKM2^vT0r6F&;5pYw<MKoH^68@FdpCdGs4El{J_J{&u8m#zA)8J^UDJXt0Jk(z^Mx5<N@S01zgRc>-=}(xBUE"
    b"FqyoDfHh$S&O9%;o&Sh)jx~RbJDtDiH`EvC9wSaAul*AHQ#5;EwzAL(IMq>dK^@PQm%5;iRhh>Vvl6&mCAI$K&=g-2%KW!E0C4_}"
    b"nGm%2J892M8$wv>dgbL!yMAuHZ#TMhVPiUEVTt+03%lRP&CB;XS#se|lop~b4UkyFWnxxcmU{-5!PACWAYE9Y!E*!4t}mL&WfH0%"
    b"GoVJfop04)f9zTA7(=a-ue`}@xv<dq9lcKuj?GL*y}MOu{_$8KAD;(`vl!zW1<#Wiy?Rw`w$80q+q%B^m_D=M8^GGxH|#lJ4#sEr"
    b"R_~;0Muh7=$ZL-4-=a)<w};6XfMmI(C%HqCbu@*J9K8Zz)L_*tV9HnQxtnC>zD5>kL)TyIh6o5lmC+u(2Kn)%Z+NRi+H-Ee^XP7z"
    b"i7QjkmKlX`WKq)AGGy-fu^^Sd>w&$WyjJk8eZZp0SvFxY0SO%46h_jYx(o_TJ^<WrC>O7l#Zsa%2`C?80-_72hg-?TBr7c?uV`3E"
    b"EthpC9LsAaU~OcNdwu&@CViU#Wff(cx$C%?0uVPLkHkxFi65O_rNY)J%3Sd6_J>qhJrL!{Rk|PAOzK8~#2pM^NvgI2VF|SQppVn7"
    b"wB`9$KnUCV9hm9Mm9@YvgsKe#E{kYf3EC*8)9>%$<jF%c<cr~}RIDch<IN-pCGDJ&tV*+CVD({-z|jrD$<UsVKk3LtuVMyDDUcGL"
    b"8+~uiD>_0OcLFGMHa1wut_8mPzG0ieBzr4$2f$7An&cG)qOHccXj;(J5J+L#Dd`5<eh#r+lL3VUocNOap0kjBQZRC^U0;L^5au^q"
    b"<*F~H7PI;ahZ}p%8U+Tjs}v=g15Xjf*Be9*N8G|^E+<m@P0;w<ow+D%aF4T@GiI{W{0Gdua?)feFF@TwmFzgOas*~XTq(c{^!_hP"
    b"cjBZ#CBL8gQ%%P)rnK^F5+R1=@1T)mX`kYj)^OPuRlG-Mz-Q{JvabxtE1g+{P;m`l!SI=hs{~GiEN)yi_bp1OC_M<WPj|MJR-bHJ"
    b"pSuMe_LA>`fV;3KE_&7>jkixhQ&+bi&BoCJ&#O6r%0sU#=B6e|O|^0<k~8{d;xA{Eq_<Dg<lw}g7&6E-PXa4L&q}b1AtatpetQJ_"
    b"$<)G)Yq5>HwRa$M^6Qni2i_3^FUll_BpXaj#@bSJ&Sdsfg0oF?H82pL@-K4uhLdsZ366mKU^?g4N5y80PSsWbP_#XfKM@9OV$M3B"
    b"?kLCyDITi!y^-iCb3g;NS>|gM&u7Jb&?RZCZdHoR3+9Ll)=8_{KDDmft+Ph6&a#{fSy6?CXYYenl3_7O9DqbN1Lk&KQ-i@=#0c;d"
    b"i%N5@i}8dGBw|rgY*GP@V4y&;;!p*3b_FraV`<urM4I-X1=U)expO#VSyEZiD!}rB;p7*nt-;<y;O&Q5g;{EEtoBNFLYyxPqz{u-"
    b"@ri2Lq#@AH(0#H7-V;`Ajb$rz$J6;Uk7ObNd1nnNgk4F2sN6<sJyjCG1d&mYp01%`h<zjv$4*@9!^8#^>ao8cuXhF~J-%bp$`v(i"
    b"`TBL4e*VoYl{7t{-(kbv(g4Tw|DEF9?eTH4Tn9}wNc^lGt2=D;Jpf5Azmrp6=;o99BDd==$2s;YkKYh|qNsFJPW^4d^EI$Ix*d3M"
    b"taHemonbb>J<8(k=2WU^Ag~_bq22(ClaV+V6o8^gv-d67BaMsthk~hUoYo^krzdvLtEk>+RxsVnMCi1m`T0?4zq8uaOY5ZCscV#@"
    b"(Ru`aGM&>4ycM(F)oa~WJ8Q7HJ+`n`d@xX_@u{vwZij5QRn*SMtL{a;+sMxI-dlPjc8GWj9IVs2Y1isjt#x_X=xU4UbmR<eZ&LYP"
    b"<<toX3UZ38e`Jly>RS0!hqMy5SFS+Fu!VGPto(A;AdG%2mc_XOWIu%ciZN^KNkFzpCw=dpa-65!zR0^Rz^%r52r+zsI^1{+1Gq0E"
    b"5Q@7{HcBP7V+AWa(pO)jfTJKCFMbEN27W9T8!W}8dH+g<eI=2w+77}Oy~Q(7%v|)E#D80!FI&vZ*_%0}GU$3)OvJ{l%$b=JnN67m"
    b"BjOP%SWP4DE{>gYPG;V{snQ!#o*pz?#n>tC6Bn((j#hx>c=lvJ5bFr~LC{E?Ocl04*?!L=8qUy>(>}P*>~<Ep?QJeRBsJn34d5Jk"
    b"jXeeC0Z)m0sF{}*IaTBzSO^$;i<|=w0d(5dR}2wwjj%0^BC-IO2)A3Vno5$<K(G3TZo67TXK5TVwsqmHuKsdR%nM~|=$aeW6VMx$"
    b"=&ghxtH>_D<D1aR*njvhXmkq$-m$S_?>F5g_-_iJ0bQj+fp@VtGSPSazS1ylU7~h`7~6+Z4gaRFH-zJYKc(t6qJ=!liHCF@e2;r#"
    b"`HH%O&=o<RPxHYjS$Q`1%K|*oe9xvDFSKOPXlEk~LF%c;dQsKzM@iL;Jb4jgCi3E)oWk(^4mKB0ZY@0~zGLI!uSFa?K{65);T$XQ"
    b"-?5Z8!;1u}5SlSxk^sU1U|HRY<roW00Jj0&QE#1Tn5)_w;a`;EknZ3yD<R*%WEf0CJz3h~v**Z!LM8-Z4lM(g-^HSXAe^5Ag<RI#"
    b"zv(J@o%YoFb+J}AO6)-a9`K>)K^pRS3EHD>wT^MHqLHJK+_#6)E&@%})Bg<2w5#R;jlVq&2I?<7Zc)mda7<SVg7w*Ltj+%}z=OLO"
    b"C02UsuZ<c^Z-=!g$|d4*oH7^oy%rQHpgg?<!DAw|N~-?_41hhvVjTIMpae#YPUW4;nkf}U(o?-qHN>(rcZ>ttH~GJ_pc*k|%R_aa"
    b"7sj9yhfcWU9<8KlCV~NWhzlhY?GLSUaj$;PjHm;qaf;(F*^G%LOgks#juV|&vx6PSu{KCyDdms&g4hMsC5yQfsCUPiZ+65tbiCcc"
    b"SLjdqbcG@#Fq^2vNF-;`VNEhD<@j}^_oHjYvShW9RbmOyw9;+9!x9pj!hyKY0Htuvkp-$f!E6|I6n}&e)iTH<K|nxZyb=nN7bFSW"
    b"B0}t`hFK_<4i3vlYCw=Ep&jW5Zer3f;a%fkzj1Q8+c|C4l-aU3@_bCKNt`hhn`CoHOpz7BaG7^cin<d8L1J{Ce@VoHGR@uJ1xEqd"
    b"8J(hk#z$xupplC6^Q7rLT5-TfBEB8oto5F$WC1G_lUh<@xjl@SW9EPXin8;qHgw{+rP3Z6KRSUs@>A9@?<712IFz9Ym49{^^vcI~"
    b"-*JFOaKw^D2%!|j;Oi5|W>pjLvKl1q=;m!oHGRGT^pO4|&v7Y;5+M9KpHA-C4Le?HTHGW$cQyc}AWTFjWpHeoCLVzCAvl<&5KVG%"
    b"Y8SEct>}?RMN@-azl;pSDZqLYylDi;VxAWYm<!;iU~N>E4u*gdkz^*!60q$rXTV>uaNc6{xD{!7bIiDm)(K!sBqmtV9=kP)$42>1"
    b"Q%BxnF>(bU&!&FGDDOnwW#ETKcO+Hl2Fd{R5T5Or$9LZa<#3fKBBbCOy&by?n`f&Q2{Z<z*v&Xqdtusq!1GWM@#9X2m;%vPbR~zb"
    b"ju?mG=QYLH2iUlCd!&>=IMVeJJS&IKY$a!-Bqe$b3N{D+Nj`yz*8|e99N0k~76Hm7L^ne(mj*V7dg*wt&=Mh&_Dc9a8)Zb^j9KgC"
    b"=dJHdXYAy^_;}swUer5{j)l%awH5~1cI#IA<V^Iu>CogAHhDe~(5NZKBm@Jn4hmdxY#*(x*$~e}%g6(bSHy>ma5jM_B}mhBP#vDE"
    b">2fh!E-L6&sIuP``c7Pl2>OSM;}@oAW(Jn$Qt~V4n_L$S6)O&b)m-Rcy`N55XvBEANTq}PSvm8bTukvjfa3@hcYZFjl0j&B1^H$4"
    b"j4rX1w*ihaZ?W5Z-i03#p;6*5ZuMmbWV2KN$v8<=g_5C)^6x#CiKNcIm?;qw=N?oc;>%$@a_k4d6)no9p08BcljwHJ?h9f8dzpU;"
    b"Pj8{ej<JC-ko|GCN;=cR320OoO)41FcwKZB5=CpJa$s~#0P5bzMNldMZb186fjK#X@wN){^7yb`Cno)WA6}w@i8CMz@98h<PJkoe"
    b"unW*%)dUXF!aN;R2Hqru7ENp!s!0SXBb}6mI-;UL%pw%sE0sf@50756#B${2L`e!$w8BX#O-nM|%BC4^SKP3Cu9|u^Rs1Dgm9t$i"
    b"f)g@cj*5YvV<W&a;+G*qA%bvy?lqxs9bg_qa~yx7_utI<!ZIxbQ;6@{HYV+69;(bSK3>ikl?z)LPW{C$u#bD%;6a)}A2TXo*j}`M"
    b"|6Gscu-1@n>W76xje@<)hvs29U0^44M9!`>lxZY3g<3;Ki8&6Zaz3xlua(XdvGVRufOqpf&z2p!QaoZ&G*HoMZ%w6r+Bj9U82*xY"
    b"#b?&Yo-kjH@5vLQ8<<5YFJE_}nXyT;Bi3wX8(TBwZG^lHxIT2<4e~xDbo{px9Y2-(AsAyeeD*<*8u2lbmmA!z#hXlk#v|BAhBbt+"
    b"A9^+hqw)LO#WSXB^u`=jag-zxCdk{Nx86pc+NhGDeUEf921Q+CKa2dQ!+sk4x#4V}Z{d&?{NFK05dIGIps8|SN4ZM|M{QZ>>BEBF"
    b"OCeY;yLXh_hiDORA5<KXs<>?2JNS5J_jN=POjo1{B!(~mxz=e%cGwS%YmEqm$MV>tub7G%1NRgbxX0;1j`1X2ptw&iu^Z<5S*Ioi"
    b"o)MMa9*)09iwo&K+cFpQlQA*8J)krmD>@}>-e&em6Aki~z-W-!`Uu}TS*=%7NYFQvLb%OEkow{<;_sOyC|)CWitf2`RLLeq%`-8>"
    b"<Ou$?Rc50ESqr1~UEi5|Jr@aFM%YZh=Vra#zzGwGS_uKe4#vm~B@|aplPsraZjEO1<;B7=zfM5WtazwWQSA9W{k~V7-&6SiHLJ(U"
    b"=1m{0RIjhCclCCs(YneDz4w4cSvK#MQ+IdK17Me21~gtBv!Y^Mbx@n<ORNhxbVsv_3IYN-BrJ9@qb;jo&S$Ew9G^@%&%5KJht(e-"
    b"96n>N80SHubKEQ{Z@d#6cY%jHJM`(3<T4zdDCakg)l(SHAKikv>&(%@fc;m`gxWEz^66Y2y-7@CNo;INpoWL+3rZWa{<@QUfX(U|"
    b"QR+7i6Et5u+VhHvE?nUxSbh4yTip$S!M@JqF(fM*NcpwXx>9n^+$D#niTjmIo%z*spt_H{_e*azH2fjX<HO^ihk&LHum<7F$u0ug"
    b"FijX_@jP=Y*Y;v4EcB#tg;7VpuJC<PLNJizNqLiJOvDJKJ!8+L3b-67Oj$v~u(>SB=LuNCii~`^OlOA)2VBM*Pzw}+Ek5rR(LJo("
    b"CCT5sF^ZSD<Omv1&`HIbDrfJp9e~fGgpyXLR&Cbf7tPE;LM(P^0iVSGQo%&IR)?Z|w0M<YO^7neOT&x^I?T-i=TmRDTkT_&?7oS~"
    b"P)t$h8MKvg{mEO1ssS71vp=2e^_SxrXtgwRX04bkDzJ1H4s9SK^5f#Es|2MZIX0!GlDLtWE8Iwuxp-N2DKm~x+8Y*ZvShJR!X7-g"
    b"9*rZ5@9P}WXwG8SR~A~J{psitZPCyGH8u7lu7>dh{34Dp^p<#IMPZyT_|VoL;1()I5rgFj<?r4SjUY(dxn#pzHDZkxJLc}NRy&`M"
    b">~(4c<`ovYA<zKiEe#CNdI!L2*RPw^j}}!}?c}p}$<Ipt$r%BYe1t=S*wQi2qKH=tEQ-MfCJGPwo_#+7E!lJSVndL99BVY^;>gq#"
    b"^$BTq!rXx>>T)sIEvrQFu#V#tLkUSW$CjyKvo++J8U(s<Nl5)oQf`~?$W^-zeQ@el{lj&u-Q`<PQI(xA#BbXj$OlBsutDpm$I1);"
    b"B}x%k=A`nX|58cfyz;_Vl^04bvA!gPk>bdUMO#TfYj^dk&eAQ*&QU8msaJ4f?%-xk+$r501by+=1*G|Hw_CtmYy8&6!<bplSUZd9"
    b"?1Z8MZkRTs1sGq+XfNCE>M$cTr@yN<8>dyok*aNq^1^zi8xrvkuw0)Edm(-px6M43!)~0+$W`#DRNk!9%;EXj(GR6~ba0?b$sppK"
    b"qGt_1Ab*gpu06jt2Hb`;jRLlXVpDQ0D3owX+6w$|6E+KsfYvB+vdes9sGp43s0}N8pW+mqdh-ljku2s<0TZ)FqukT25&2l)$DV{w"
    b"<k?c9u4mOoQ(Xs{O^4+WvS(O={sdV0@TQTF#z;D~Kst>(Ceq_v!ZgE`I2dk^1(}d}87C9pVL!u!gS4>A8Q$^CSzJKq1<k`vdU!eo"
    b"N+q`{29n9k#E>*2t_e{AY6Ya^5uBea$RK{G;S|F#g^KdKN*C-P!5pjj5%rJE*46{83A(5~Z=$AJv8p!KZ2A>l6|!DO6>XAjA^?)t"
    b"D+TtD(3P43pcV&6Pa%|tVkH*Rqpz$OCl0o@U|I6Z#nSo@udC%1jESZjj5M$?)szgRSU_xV4AP9~TOIah)Ma5KNneYVsb&#TlK1ui"
    b"ziAxm8vO}c{bD|S7K|2Q8*D-Z7=MXIgVA(4%cWQW>L8uV)|)!x1xZi1pClvv^b_n!%R<g#SyU$8vhcNKscaiE6U9&e7f?$B1QY-O"
    b"00;m803iT5FzN{T1pol_5C8xk0001XVQgt+VRUJ4ZZCE*GBPh?Z*ysFUtxAJE^2dcZtYjwZX-nyec!Jb`FYps`-KN2SOiGGE+P^V"
    b"LTFTdOGb=6W@emdfqmr%_zJ#*KjBL_9VfPv7?PEE013+;dAd(mS5;S?s{ZL&(=19iuC8dzi}#wv>$9_$&C8yqsf!I?3h{!rY4N<m"
    b"wwq}lGp#BtJH`t0I^}G<RwP|9S_Bpna~R<|Q{arzZsj@;!!*TqLvy@n15MXkC9O0S?IYtds+4WyB4(akE|O%*CJ-mb<xa+B9=o3A"
    b"VXRB_l1Z@}zo0Qy<=Z%{HZ*qAum<8MOkr}GY2HqC#U`&)w?4mKg9+HN11??-&F10_tfjuWHl8nCL-B`gH+6G2tQ)!{Y#jQ$z|yzZ"
    b"drsYI3thV7tu_}hi|yYr(#M3?Z*N{P@WI!-{pyns&l+Lmiwy>zALh7T8vFgHKQ`Jgwg2?T#m&@rx0prTY}@!I_PN?4+3vHSy&AhY"
    b"Pwf<G9fviXHRtLnVfTo>Tjw@xOUYxqLt~y>#iSN{(7Z}hdo_%BZh-4)U60C&!$$QSN|#fcyYq_~UhjtyM><w%^SI4>VCv4hnfi9_"
    b"R@Lzb$JA{uH|<5;p&L@WsY{L2S}QM}KLBm}Deo}K)Q?!Qd!WlZlDM(f8ReaG4{--!nmMJUm*#=E>ZqOhWu#TLUl?^?6ae+W0U1{9"
    b"#k7;j?#LRp^JY8Wvr}^Cp`JO3J7^~)Q{Jjm@=jPQtkwL4$U6pe&!w~6n^Qs`+N{M1fhpfn(pY1ag4H*`xBJ7NhV2-0yXugb(*+4_"
    b"YOb;DNEViiF9JVKAy|sRdtWf-bTB+8mqa$nW=)KHO<8Lxm@z7buuqspxq>cpjxz%Bavl(8*ZRmqAmfk{%@q6Z@A}^|dB}<NfY_`t"
    b"TEjl}L%a{>_5hwoibvKQg>z2ld0NKlvKpzRu!W>|!K<iE@o>4O;G8TT<_7R2$W3^ajk1coEt&gBTqZJ3Cw9yVmtD$33kK?k^{xD%"
    b"q)WznMnZ^~yooki<w_RBnX<$pCvAieN<mXwTv9QW<YX*TM@Nf$p*&_VLSDnP8U(kyFbn?XI2VpZ#zHqO$rq~~FIkylIsOPQgeuY&"
    b"99u}f7_N#bOequZ>{7jZdYdd2&pK44qheX7<P_XsTndm%WRne+la)F%9d(3Ph0-z0LLdw0ZfWxEv!nRiaWQ`?7poIoY~}x4{NLtc"
    b"?litnA!KU}^!p3s5!(rGgcMIAWTd>iqvvTt2CZ=^PHugQklo{iY>f8e>4XgCkx9A`Bn6$&h(Ylbe3BU@N;-`+*PLW@9#rU~Aa9gI"
    b"V#-jQB#|E_Wc5!IGLz<A2|1wdQHji3W|ZJynNZL^5>l4D6dn%~3mKlQh};!!$Q5mZ$0CL1_Ax@vnt>iE@l4T}Y=b}|M-VVr9$hj1"
    b"Ya5kyF4t;iC?{S@5h#IH#u(GTijb2LQF?UVnFRNVn<xz{g@WhcY8IIURT~FCMFssGH(W@rWN=zCME+?)UJoy(H|zK`M!p?5Qn)@|"
    b"y>8CFdG&HP@Xs(Z*MHB*>=7=08WR^ng1&3eqOkiAMM8fB(ormk6mT(eI!bA^VL~T?@Ts+vTaz#&P&=#$sE<tL@L13)ZkZ(_MmWh7"
    b"eGVojLN=sSNLch}s;0S-23=WUA%_@>2#7ck3@&|73tCTTXqYvm5?T}#Z0V%HPlga;LgbLN<P&A*$$Di{l7feTu7xz3MgGK~MT1yb"
    b"1f5ijSS2ILtavJ*?BEKc=q)JCz;lTsx|zYg#S>*^vqHylFKGAoyuP~xW#;wvaLq$tREnz?%j*!i4dC6yxm+!;FU`%*xJ!Q2AlB;L"
    b"`uE@Pj_^LP<-P9XA^MBD=^p-dJ;0`0H^XLLHqHAd7X0zcuLt}Ya_t6NKd11oKReO}j60k+HA9=vzx?<F`l~#ne!SBL$S_d(@4xMQ"
    b"dy}Y(E9(1p$^fQa;a{Q#3UyQ2ZZFo=!Fvo}YN@<;%ILpBUFYPH=-pLJG899pjPvNMKvJfj>$A7d{sd4<0|XQR000O8H+Obj@;w`H"
    b"-3tH!#UcOz9RL6TbY*jNb1!dmb7L_wGB0Lfb97&GWpi_BZ*DGddA%9^Z`-)_cmEYU4FjY`Q5>ge?~3{`pX;<ilO>4LY`ZidWQmS-"
    b"kwih1?0DV%?|YA=B<jQ04FhH%u|+<<?=L=CmUWR9Ecb&V+A?yzT+Ycl%9EX+GqQ_{4e`mkOktO&eoPV`vY7BSDK?B`ERV7coQ;KN"
    b"S=MM2B^l2P5)}K4iP1Xei8{-9EQsEW^O6RBuwfPSZ-S=^HuH;39IYzI8+fdM@-of#3aW?_R)GKqYZ~wpC2)y|8OufrDh6q2!qTz="
    b"y@Z81Pm3IQ8I9(b*YnTx)30PoCU5C@JjTD#`OOj*-i$}{n=f>Ec`;wW<0))>Ui^c8y1x8C&u?c}3kftDjs8;0VkiEKi2li@r_Ly3"
    b">so_U>dSWCjR<^JEDbhr76r2@T}Lsa)bVmAc)Vq{<7IFpEyTm*k(>}qs_i6YoC^`qJQBf{N)%qU-&qo4&WbWmm3BP%Pf>-oC~{i@"
    b"Iu3A&{6vC^C@Etf%}6WmY=qXlCH_+s0B>E+AFT7golYind2vOrW*;x+)}w@%u7T%0p0U)n@|EQfU)1LnR)fcC1H|=1JBBloq~nn3"
    b"R8a?BgV+~>oNLf4P;HcIR44|eQ5qGL+JePvw?^qS#H8)ZGzvJ7)RzA;r?cDnCwhCaoZq|n`04ukGo4?5SjeX<_@Oq>CUW8C_WF*_"
    b"E-#yh#orh6=IM4Z`v6bDAXQHpD&VOo3=SlIIQfy@%t!S>l*3ao)mMER3f(@ZBJg7du+72BKp($c(7TJP#VuXVXO|0Yruz7*6rE!+"
    b"_d|-Vg{On8v>xq>1D6=ord{$5B5PyMz(3g&5a>$Uf&wB464-r<m^SDLzV^$wfOCK4DQoXUpyIrgsR@M}w|8@v@Pbj{Ct1uw*guCn"
    b"#Rg$=7BgQ+pu4>6z$8h;DfoC8rB5}M#`NH^8@htigH}1eoGm}mUuH|wAi19mowx<9&8~)kF|`b$NBHH%uRUwSA%M44BK87WuJ#2Z"
    b"uWDqDhb~K3<$BF>yK)db=JZVFB`l$dpV17`O2xWcqv}MACh3PEq&30UcEyi#7_;3d(IuD}YKG*-p_98jDp>1m=iKnIEC-VZ#rKG|"
    b"!=3!Al?#SYqnn^G<Ch84lCew1FF(m|2|_XLxzdTN70JI^avF#F6Im8KcqTz!j0sEqRm_B}wihe*LJXHDvht8^<U@(xf`9Uy%$K*G"
    b"f$0wRi`-8IB!2L2NKcGxAW5fO6>?aUSQVy%YkCa|QTTZ==y|i78+v_yzFgcHz6VSousn3sSi{dU3L1Wba$biGFw56#!5~LM{qoZ%"
    b"X3KLfB5}#Y$m#fr)*a(MsMGH>k|Xl^5ev!6`ug(r?CVQ7{`xY8zqf(aMuZ>joS1T(=snW>^q^}CZ#aLZaMo^D5M|6r>d=K6{}iQD"
    b"O+gA%Jq-8^<V@|wMizC4;(P&$ruU2a-Sw^Y=!|-~9dhAs;M7#?Q}C4{3aHP7Q9_DsR+$l@p{{1)!MeM@c{?6YtViS|63|2m^TdO6"
    b";#1Tte2*vSQa4-_$FmP}vb_E{K~on{SkRj2qO<!`Qgc8AFY~}~rW)hfT4EeEbzNysmv!)z2&1G{qDnK=a0vx+NPm@mkK{?mpd)*a"
    b"HWg)cnF7E;+hm6Ff2%+g`M&3;ps{f{Chw<}gTGfxultT@dbKV^0hpcm5JxF5hU!=!NzG`l;I&vi1a8#6c7g02Ft`NsK4biJ`r_VM"
    b"7K4bjBporoFUq01j33=r8i>KPI``JWT$!~A1ojfJtZ3I=Y}n4R%dj4?g$0l{Yppf}c3Yd;6<JbJQSi)&IfF~n*BggD?1WoCF4_O;"
    b"i?wPL#Y4K$)c&t3s<q*VTR#mLT|<XZDMkJ^Bwv-`6GOam1G<>{@^*4UY`n9*>b1y?G`kI4vj+Ob_Zn|o4tbXZQc0BB^(D})SUB$E"
    b"ar$b&%&ugGdS<theVu=Fu7WNDGNL3pmH(Y?HZc?%2^mV*FZ4qv_ang!=ssI5>5rz0>afEEF?1mGsbr$CHCxr)>^=$^zscD)V!MME"
    b"vqW9odfuy+QN8L{ry}xn9X-)!wy#PR7omRaH~+aW>lN&M`@M55fZHU~8#RY;u?}^st3Axc>nos0r(=Ur>F{Xq=DMVK_4H0_&AbRH"
    b"_919dJ{2}ngLE5-(vK;GTmfM#;GXr((xk0-6%)TpnvMB&^S0w8gN_Zv(K8qJ0(BarKjB;TRYWLV#{7b?Ez9@h?2Qson62Pv#xk<v"
    b"aA~g;R~7A`%yH^KAa2qa&7%Y<b2%(%a7aGzR-wWWV(;`vhy0mLIvUUxv$bHZUiKh>Y)i!Qc56AkWpGZ*==4D-1KkhPu8Rz$A1xSo"
    b"FY|MIATX6<9Nus7-#nN+DJ5VSMrn)cVSXOuna9Q}r2c4@CEy7P-z!k1TRRYD^@ck=n46+|cmS=!5-#qcAwm-<HiF?}g{^vy6JI<x"
    b"k9qqs;4#mk)xvwCXmD)&TsRI2uGwJFArQM|ri%6t?Vue{$oKT$NTGlIvE~)JgLHa&4|tMs0j01}Ay{C*RGm;XJB=1<S8GKN*>L{0"
    b"21LdfCC~#$mxNIc{W;I~E_tOBkeJG=Up0TLa${%uRbx{Osl?RHKbcC%uw&+DyUN27MuqK^;9XGF+h%Bz_%Af}v85P$Y9(ba1yyZW"
    b"4HX9=mD5)vA45?nsMLzNDyM^XEi+CtA%_XfCozAr96dDLS=a(WF9?}zYL&(M_(wHG1R$e!U>%iBpgHa}9H`Q=m+?48=ap4ecC#*`"
    b">NW%DMD-c$NIaa6LLPEt=WT1{K)pqQ2;@nnyZ72|ox7>pgo=9FTHZmdHo?oe<jm}U+Yx}9*jC%U7U0nBpdrw22Py~o&JfHb-f8Wj"
    b"uWC1O*vcC+Ra|_xsc(CdRu(yH!By<G+d<U`cGXeWW1|=DQ?2a_&FDss7o3Ai8l3R8sG@(nO)A#m=IN$Fw-b#Us%@$(VE0Cl_|Pm#"
    b"N|k3HX|<f7)}hNh;OF=;qZeGR!S>#me=6askcMBjesalieWIt>hJQa$_HD5LOvZg3%l9qze}J$RV|_eI_~UK>;b#RM^K%z(orkIj"
    b"MPAVlA<7Eq|8vGtpvBTYDI<lom5jZ;vPQ>Repr{)E_z9~6KVC8759{2KTpjV7`*h>(bUZmn0$<-CqL_~Xt#CR%7;>y_;MIGkQ;N5"
    b"IkfwiDRe&Q%cRJiyjdGmp&j&wK2tdOgI~5j)<dVthQ8J`h2#%{S>**Cj%O3d@{`HyDlq#2-YQP=TU`iP>}O)2qI8@9x@s=RpWiIm"
    b"w7w%&^D0!mkb?qdRRtRM>z7=q%m@}BgZ`GTGXa~RUbn-d>IHFA=MbyRLY&o7okMV|Ej<_zYALLRxThsKfENq__hAWKkpMGSX8=#e"
    b"fRt?XjeX2PCkHVnk$`0yf|uZJ0hus!QZJ9lj!}-idze&Cq6y-t($y<`-#Y$p(5R@aHBv=5hzCDm0sRtwd6HWj9Nfa!!gwo-Rx#56"
    b"oyNM)E4GkS4H#sFl&UqZ)KUbM35+p>x|y~cA#^zo?Kjjp58r)5HzWr%w16aG<BAuSNhWONelGO8A>7ZV69?*q^)(&pnY6pAm%;K_"
    b"^D-4;;0gquZx}Qe=38)`iJ|k&u;AOarQZJUJaXzyCYBu4vdK@NGTWNnpVHfpzbwh*&FkY#@4XJ?p6ofXE$3O`>8&8_D$%x<`!q0N"
    b"PSx=lL=%6)!Erz?Z_f25Q=8@)*)E&oTyyGR4jal0quFcidweBWZe|I&if*8q%ZJAXvxe2<0u{_^O4d-p$tDI2+<UAr5?So;Elke!"
    b"yCjX;!2(b(N^N&)pfX%D$cu^?=oxbmdFY{sxOwpc{*8Hkhjx^Fnq0!>!}t-9<WUA%kr_^4hi*$sy6Hu7M#n3+@Qq5>^0?`zdv#X6"
    b"yx}`JOTcgS2v^2|Tbbs%Dhi5rw<KsT4$rxa@vxVb1+wjo{tZw|0Rj{Q6aWAK2mk;8Apo(Xm_5<}000~T000vJ0000000000004ji"
    b"00000Y-wX<ZgXXGFHTQXNkc_0ba-@7O928D0~7!N00;m803iT;^>=1hF8}~bi2wi>00000000000001h0RsU50BmVvWo~n2b1zR*"
    b"Q$sCBP)sc|E_8TwP)h*<6ay3h000O8001EX1FI3`Y!LteZ8`t|9smFU0000000000fB}y%004Alb98erZ*y~FF)}hQV{dJ6VRB_("
    b"VsBw`WG--dP)h*<6ay3h000O8001EXtXj0NbOHbXECc`mCjbBd0000000000fB`o`004Alb98erZ*y~FF)}hQXk=_(b#!TLUua})"
    b"X)jDkLq$$gMJ-K9R8UI+0u%!j000080000X0MG(7QzZoe04x&#04o3h00000000000DuATL;wJEWpi|MFK=^mV=*!^FKA?JUv+e8"
    b"Y+q<(ZD}ubZDey_V`yP+Ze?sPb9PWm0Rj{Q6aWAK2mk;8ApksX{r$KE004Fl001EX0000000000004jiUP=G}bY*jNb1!dmb7L_w"
    b"GB0UjWq4m=Z*O#8aB^>AWiDfIa8OGD0u%!j000080000X0Ie|Ek97e60OSGy03ZMW00000000000Du8iPXGXPWpi|MFK=^mV=*!^"
    b"FKJ|KWnW}vVs&R<W@%<`E^~HJO928D0~7!N00;m803iVM&&B=N761TIOaK5H00000000000001h0SHk50CZ(@baO9nb8}-cGBPi0"
    b"X?A5_ZDnqCE^v8JO928D0~7!N00;m803iUXWzoX$0RRAD1ONaV00000000000001h0T^fi0CZ(@baO9nb8}-cGBPi3b7Ws_Wo>VA"
    b"c`kEyP)h*<6ay3h000O8001EXYZztYUlafUDog+X9{>OV0000000000fB`{j004Alb98erZ*y~FF)}hQZ*y~FF)}h=V{db5Z7ySQ"
    b"a8OGD0u%!j000080000X01RYlzaa|%0OTY903HAU00000000000DuAAegFV;Wpi|MFK=^mV=*!^FK=^mV=*!^Ut@1`X>BfZc2G+J"
    b"0u%!j000080000X06I49t$P9h0G9^<03HAU00000000000Du8HiU0s~Wpi|MFK=^mV=*!^FK=^mV=*!^Uu|V=Z*qAqXi!T50u%!j"
    b"000080000X0GT4~AJhu~0L>o&03HAU00000000000DuAUi~s<1Wpi|MFK=^mV=*!^FL8BYY-whBUt@1`X>BfWc~DCM0u%!j00008"
    b"0000X0PoJaA?F$Z0DMgV02%-Q00000000000Du7jnE(KEWpi|MFK=^mV=*!^FLHHmUt@1`X>BfWc~DCM0u%!j000080000X05S!q"
    b"DEJ2e0A&#X03-ka00000000000Du7?v;Y8fWpi|MFK=^mV=*!^FLHHmUuj}xcwb^~Z**U9a&KZ~E^v8JO928D0~7!N00;m803iUR"
    b"Nd{F`1pokU3jhEc00000000000001h0b0BO0CZ(@baO9nb8}-cGBPi7V_|Z1Uu|h}WiD`eP)h*<6ay3h000O8001EX=DUq2Zw3GW"
    b"lobE~BLDyZ0000000000fC1^j004Alb98erZ*y~FF)}hQbY*jNUt@1=aA9&~Ut(`za%3)Wc~DCM0u%!j000080000X0OUY=eMkoY"
    b"0B05e03-ka00000000000Du9R$N&IzWpi|MFK=^mV=*!^FLY&dbYF9HZ)0m;W@&P5cVTj6E^v8JO928D0~7!N00;m803iTn24pwN"
    b"1ONa+4gdf-00000000000001h0VB`=0CZ(@baO9uX=G(@UukZ1WoL3>bY)~;a&&AjVQh4Bd2VBJVQpV*X>Mg=b!J~;WoTh`X>W2a"
    b"b9PWm0Rj{Q6aWAK2mk;8Apj}!nEXEq005*H001fg0000000000004jiMAZNQbY*jNb1!yjWMyw(X>N37XL4b5Wn^D+bZjqjb#7mC"
    b"bZ=v8F)}hPaCuNm0Rj{Q6aWAK2mk;8ApmDw{D{~A004*s001EX0000000000004ji%ijP1bY*jNb1!yjWMyw(a&&AjY;bK~ZFOvP"
    b"Uu|z>Wo#~Uc2G+J0u%!j000080000X0D#%hZCpkH0PFn&0384T00000000000DuAF;Q#=1Z*OdKFK%UTZ*y~FUvg=4V|HI+Wo~0="
    b"E^v8wP)h*<6ay3h000O8001EXIWX!7`2_#~^bi059smFU0000000000fB|_Z0swYlY-wa+bZKvHFLp69GB0Cqb7^f~VRkVtYIARH"
    b"P)h*<6ay3h000O8H+Obj@;w`H-3tH!#UcOz9RL6T0000000000fB~*90swSnb98erZ*y~FF)}hQW?^%5Uvp)1b7^mGE^v8JO9ci1"
    b"0000O02lyO2LJ%ZIsyOy00"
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

    from fast_session import is_simulation_firmware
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
            try:
                simulation_only = is_simulation_firmware(path)
            except OSError as exc:
                messagebox.showerror("Choisir la ROM", str(exc), parent=window)
                return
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

    def launch_test():
        nonlocal running_test
        if running_test or panel.controls is not None:
            return
        running_test = True
        panel.power.configure(state="disabled")
        test_button.configure(state="disabled")
        panel.set_status("Préparation du banc de test…", active=True)
        report_components = component_reporter()
        fast = mode.get() == fast_mode

        def work():
            try:
                def notify(text):
                    test_events.put(("progress", text))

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
            if kind == "error":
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
    if args.test or args.test_rapide:
        def progress(text):
            if sys.stdout is not None:
                print(text, flush=True)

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
