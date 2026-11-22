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
PAYLOAD_SHA256 = "67ef69b09439fe03309d6c0ae5034dce039553b0ac8a02a5eb9acba7ee4c6fc8"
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
    b"*&q(?jZjs)LXV5Z&E8%fg}IR8ai@}RP)h>@6aWAK2mk;8Apo1j*&}=x006E}000^Q004Alb98erZ*y~FF)}hQY-x67Uu|V>buMsu"
    b"wLIH$+sJb7`ifa>ofK$OT!N&iOBqht7QIm&SyC(=Z{@6AED#uySb+c+7g0Jss@m7{o~l%SAc^w>d5`{Nza-sr0cL<9ByaYxYzf5l"
    b"^z=;k^lf@%S=MQILrD;3>&Uw!UL25=u9BP*KZ)}+iSTz!{hS6QPe{I`B+C>3nw-q&Ewt@s;i`zdJV|?&W$o;Qt96p*<fkl&cjjrb"
    b"B0m?jphUc$tk(Hmmt4Zvi2gISaG-pdQZESOMG1IA<Gf3**n0sJu1Y+sBu?@q4*i{-%Zrn<v&nnn5^MM4$G?7O?VL`Irx$-Zy_~?i"
    b"es4HnFV4@VS10fID`$_rIypX_R4)gkoy(K&&t9EQ&o8b{&d)C4t!=%IXkm4U^?|0j)!F%Qay&VoUcH~Zx_UP`yW%icsTbxCUl8nd"
    b"S|HfP`^krs$q&;%pP#=&n9tU$B2TO%G6ERq;osnCfKS~$_B_1b+1Ux`oGfXyp02#~nx^*JOW6_xH1pGNorg)>Iocuc5o?fNhjC6*"
    b";$`s28u&7a*AfcaSR+RZ#K4>0sW+ohIYdrxbJzMum_Y7b(|O_-nR}HMv`f}rfLw8HAl&J6iC?5ylDgIs<YWL7tq}Lto_}p;VL)9g"
    b"qVrrdu4&BJ>XKP8n?)2J&XSmNl5on|GTGQ-V)%)ZI7)mkl0CbkV+l}UWQgSJa4ts(GeDBF)(S0tQkoZOT)rv^g7vscKpt;kN%&+s"
    b"HK5)m%$Gsx0j2ep<c6jx%sQn(n8G%(ap4+JUY@7ntjK9*Tf2F(UL{!$%dNwfeBqr0Uljg#$xlU=hx0qJ#9gvUJs><@<V$z3-)H=~"
    b"bshe2=k9m4`E!C6uJ!GpKO7Eb(0`8K=KcAY2JkJVQAp>ml_gP#-)Bh*6WfFVpm#c)!;PsG>%hzDGz=n|d)alSKp>H@zCu7YVLVT!"
    b"X_Dl(3JffU3FOZ1kmvgAB@GwLoV_2H-B;f2^tQ`>-PQ5Hx=|W4^6gI7)Fx3jDZaH~5m#Ys;~S3umh4vI!04nu3*^u;?sQaH#A!Wm"
    b"fR|Hv$tl+5Q!WJ`+q5E00!oZXL7g=VnyhG^-q~~O`DdKS{qxT-$i3Bo3}^^y9wZCaqS~7Nk_JUY?P<&YR3|OBChS1meax6to3gnf"
    b"tF0_%>&-!P*~31}AN7Jl%M!L&D;*6zq0?j52<os?--~@zio8>23#DJHbjk(Jz?k0I9YbS7C&G^R*3_nG1C=SWHQ+DHcU-3tYX)}m"
    b"+TtkYNlF+P31cu%FD7UYUZQz=@fLOaN&M1M(27Nvg>k^KcT3K9jQCEecS99?=S9xH9rH;(h8^djnGV(nbh2q9D!u@~{vAK^vW%dM"
    b"@`k%3*-^Pn(`guo`E+V$G@5sD{Xu}c<QZx|pE3)k5Q0EG4g(9$AM{4-1x@%%Zx9ZVtNJYpCmBq}cQ5l>>TNKGd@4Pxng}s~d6)tO"
    b"b8uXx3s<eUJ*2x+$2?EH70qNPv_&w)w0zq)&_Qo~u-*$qJC71C2ZIF4#HvpxT*O{9^^+(`jU=yAdK1#kbe$$X%`)%~U1rV{DHa1U"
    b"_GmkIvt>%Kov?A&MD0uT(fSAa<}%I-P&9!!zimsxStu{6f?;bWBx$`~foVn64#LV5Y?sKjU5B?c%G6y64l47j=GMjdWBi%*yC<J{"
    b"$NP`*U~lhZZ1rgDC$N7lFZ09D(k5-A>VQE(h`cn<(Als#+75x`2Lo?IYlnQ}vS-=!oD9h`PAB~4<24LE^hfM{^1`jn0pIAIJ2ijF"
    b"3o}YScu_$oX_}<AbrRor;2J<nhAyUX-6=W0ynI7$U|T1^*MLTKX%YhY+$E0QP?J~ym?cSM*B0Bfhi!}Xu^6`$KCY7}5^S6m8F;LB"
    b"KDttT3r{hc02L7>3uUfM>~aoikS}d>n#4Bp1LogmJ$ULxVN6vgD9Nz($4})8RHrG3IVjVV?T=x<Q#VW5HS}@Fix&u~wV}A+P=IzC"
    b"F~GkP`8~z&9r6zh!BImLU^5r1IMb<7sRA`j!I_#z-XcTtXk4sl3M$CfhwRoy>@>$>tB2AIqv2$qk>LOYmW=>koUyS7I=r})cjzd~"
    b"F<`@{*^dm_5&QYv8Gq`4Mdka+Uyp|SR;LF{0yo*VKK6;#F=7|<?|Ex9=QbM*mXlAHFB$=Hqr@^G07_)Xx%F9~`mz7%$Qj=gQoe9L"
    b"soqtk^FcDYh~sHmQ1<)AZ5j}LtwEA|n=}L#S;r@r7pJfOg;=o87=HJHVztif&lVGG2s6c2uz(i$#wfCYBzT6O_oz=SP*j};{&`en"
    b"%bMq+?L<Kt>_zcpfUVg;@zkdJh4o{Ke^A#<%q+4Ap=j;*hx>Hb8IbRo`>bH9Hg6a0N8f3g24cl12!3swKxvUxBLlRTE<i8LrWwuc"
    b"x+>*v+ODH^Qgu=-5=ifwTk4wLNkh+jf`6Y+fe<guYuo`VN7o|T(nKVP>2DFFx%GbX?)+*3LXGQtPx`l?VeF&+==Q!LAB>#R(sxXg"
    b"hQ4)owO@L6m*6`<WP9PoG}`LfL9`Pj8;psrVY!Mp2J5G&?``Q2{FqWA^MoZmWMZV8Mt;qb0s2cmHgN?JdZR)R3u4M|I+)0$WkyGe"
    b"ImKDKbLmG(#>0=d9w?}~cbXMZ-t_jQhZe591#R`=vZP4;M?fIdGDFO9UkETWfi+)p3z-c^(g^jJ1o-KaQO&Vs7C67|U4jjW7azRT"
    b"zCpLewMgyrF|NO<`zk`Wn2>#d?Ew@L^6M}E+Hjb2FE6q!9UuOdQxL&MpLHliN9$CB^87r!3G=&c+@FI0ET=0RdstgrxiP0q4NC1%"
    b"zAfTBj9Bus9w<<-^kHruk<mkeov@o?A-f9AYuw5r&G?o%)pGlm$wX(+CF3r^U(TRY>&nwi^Dv5BYnJ3o3<qzaC2;j@83*Qe7dF^D"
    b"ToftA%*lrNvaVAH1vjLEb4+kK_?|N_)re<(8z8+!8U{9CbYVbFL-mwF9~b79<)MFl=UQ}QiG&=Icc4x<+0b;lNRwi%4Jt-40&YpP"
    b"mh54mT%=wXIXD-#(plzu&)>eaM2O?=SBXDxg)pnga)gHm!}0LgGNcgo52g?|%aEB)kcky?imTIPv52UNx|S(u8E}<u>s176OG#1?"
    b"FHIl*8#Zb5>o5P#A`f;1@$iLsH`Ip+iJ);TQbKe50;0d#cqt{>!<UHqm`9BtzGOXh-HLS1WB;6O#JfleZKoF{$#ns4<<(meZdfxQ"
    b"9*K$ri-l(#vgd;}wzbB_p5k12<3SXaNghisIQufzWRJiCK^5jp7Rv}*@+AlqL>HOcZz69js>lZ0m<}Fw3>|#%Jiz}*KuO_#z<*=@"
    b"pYOhJ2jk)4029GUkz-f`ublDV&@s(zDpt^leb^=N&l&Om0{h6>n~e@s>?X9J-vrmTA>ZrbvC3hW?3bv={r$c1{ub2L`A5kDzA0XD"
    b"MGJz2Qe|~o#B>Xe8!rvLSw!8^k~ERXB>m_su?b@#<puN$`Z2C`b^R8i<lt?B_Qf!o7yC;*vWdTzd~VU|XAY(z_^RJ-)6_gM(4tfs"
    b"K&4V0Ri#QL8fQ|C-ZC|+84gY_OX+KSj3F*}Shc}~igO%i&v|V<X@_y_Pc=?l*M&ZKyXB@37=-9DuM8(r9|*!CpDvS#CzT96kyET="
    b"DelLI$CJsPCFS@MoZOJ&sy=*48a@ZdB~q?$q(Q{2YviqFfyYz5M>2dWeLJ4L?TNG)|02>xO0t8UQ)L>n850^H>Pp_0_Hm5sVUknP"
    b"tDGWpDarfqUtby}vJ{iOhLmt;6nImehQ3Kwvt*XsR--V#Epzn)VZ~tL-hk0CbW7ssZcFx*57P6C6wg`hhDd2pkC=5GSg`Mfr2LXb"
    b"?1=s)@{z+sY{>hVjcYko>m>dO`;sCi9tdAfKm!zLXKyG3OU$N1Q&z1wIfL!|J^UYx`fF)?dq(wAW80s>dvD>FV`3P3{7+<8UO)h4"
    b"YlrV0$+U6Fv>?n-$u*3aGSF6*sW6W)Oa*-!yVyoy5zb>QI}KN%aDco;3hF0>uw;cNG@t-614~kG4cL0*6hL?Y2ysjL@Fgg~t<OT("
    b">ts%2aHBv!fy?%DK_T!aO!qvAldsk^efZDfYnhp&3PVDl$kBSeh2-YJqui{Iw3Vd|z(@GnfPWfu%WjYH7SLc_2D+|d&&|>zFMV5>"
    b"Lr{=6@2`-X3-o#cTJ>{##A<ihty5q*jSB*JO6M42$Q(^Z7UF?q;DHX0Xa+J-+%kdE{bg93HhYfkCUfp6<{YfKNzAZoDP!|_=r7Te"
    b"KYep7B~7|Bn})OKgAWQ$5T3-quU-s<<q1C8nvVq0PLkxV^zZ#-eb+dz6R3JsyqJZ5q3&Q*MvY+oqlV1QiZFt}*$>z>YK{CH04Ew|"
    b"Im$YpYSW1;J-lJ%u+)VXv(cIXRZoP)VdYl#$n2qH(BSb9wu)e#zHXvd-WnX!1xo_h)~gQ=hDi9Me><EEz$>>dtGJ7+EZ77fyOi4!"
    b"=+PtZJ>SP1R7f0<GjqskTkk+<5&KGDA05M&^Wr9DQQ@4XE4FLuvaO<j*Mk0^yaE^B`qNrcf83znBj6^&!x|>wgEob!0RFep!+(LG"
    b"k|khh8Q`^-A^ziJ6N?evY#$*j!W&P+KJ&5`<llP*03rTUu7wf*E5v^c#v(2lYS5~<onW<K6Tx2389%u0*)pdE!`m|OahmYp-+GU-"
    b"Dn=gT$ghe8YP`pXZca8}SX+iY|05fc<&(vj4vzT&4=9-&;5fH9V8TQM^=VRMyC@z#a+Tn;$b^ex%Q!Fshz^d$%M-*{lVdhIIL4rH"
    b"yn@8x4TWFI8kS=`{LNo_YZ#*1G<et+p}y;4b{sbyssgO(!DBbMrS!}_tH`0Uio(T2Ebr*z55o~$IG0r$Rc#6@$${06!Ft9%t$g|g"
    b"&AY?~je#q2$Fk%6aogdZ$mDDJU}a=I?_H+=zi1F`XD9NbcMwW!UF0^K|F%;OtujV_ni)5auG55S3oeEoy+dB*+|+EF;566jcs>P+"
    b"9nbOE`%Xtqo5ev})&W1N(;x;xxzT|{N{V?VbL+()>D>hw_-q%?aqhWW0we9zz}IP#C!qgr>xXyK<H_mdYBK%d<m~wT2kFS*IRtI="
    b"lT}*+h@X+Eb!4;*BB$s}h*KRrIH=d>)D9EytF~!`*NAmUbtk)PcF$_UB%Q&^u-76vb|MVJij!c)z0~HzT{AJ0X}wa*bnMX*7;0y~"
    b"TX&A3G@;r)+s9(>bmGf3YNg+FFw^c@cZjPV@BG%uY#q4KpiircpPn=?ag?Nmi$69(H_YmGKGmdD$%?2+6<(ED7MwPlWVNOuOp4FQ"
    b"YmZn>wn8&6(Q#{@>56(8im&y~V&xQgdOxa`o(}}Q2GCmXnWv$j*%m8Q!D2Uyl@bk_KCnE>5vQXvt0v3FxkA(Gq+C%h_1K|7`Qhcr"
    b"`@_+|e_9@{q|2N@!W47Ak?bz}JTdKsrQVDuPsw@7Az)v?VotpPMqnrD74B!#qdFzfzN)m4g+(qNM2%@C(|9FXCV{3YEuy44aV-U^"
    b"q+On!E9_Ck%4fV(<%-c&YwraR%wlng7pX;Eu(P>Xz954Uo`DE?!>_G1_X4ZPWMaL%7cU}eL#QzjwC)ZhwfH15oX*ghJ6b~j+wtE1"
    b"czmc3wGH=}9X4{@;}Umu$}t=bgMp{v-W!gcp{L?TB`RW^Zx7}(XEa2Y@LO-+Kiu1AkG>Pk_xWSs(8GfR{<uej18P1+(*Tw33Q{pt"
    b"r_`k-->G^oTYZ4My~A-ZJY?Nrjb?(<@%&&s;&1my2eT37kK+Tn*WX5-0;qIXkcy#dp6v{LnJ!;4y^4&lV$CA+y4gdlmPgm{8L<V2"
    b"oP!Se?mOlwiH=&oSptsMN_4fc?{lZ~^zPfF1tM0UNXpA$SBxX1g<&!uE9nSXl74{a6nn}M%*MRAMHWEQ)2%90?uyx9<~Z!y&LVSF"
    b"9a8gFq|^wVKx5|9=p~TiWmR(~`j{$iE9E14HDNS0r06}9jjXpC%w*l<ZdYvDiAj>AL1wF`F`^@iMyY7n7xOuZhM_u{c?uR;RAVT$"
    b"(Oe`BC+|$ap22G;`s}b&*J)L(-i;SV$cpKvt9)6C3nh*uc$W<N>@Ey@CkSURRhr89O!de0@!JLj`u9=x6_^gcO*1;sUN4nc0;s{o"
    b"Vyn@s<b!{2T+|7|n=nh#YI^nt)POP|Ov+&jKqJ&%YEVl9ltPp65VfMcN0voGXinx!myB54i*>LAWTr|eHY}SB%VrcT=ox4YG}<=i"
    b"upDz(9}`ED<JKA(Ddw@e%CbWYJ5blf)&N)}&@3Qp6=7q&nTFL2D(l;Xs4)MZcVkB>NE}}g;_#rZxd-L6Ue<S+d7#G2URKO956ky#"
    b"fvQ>wqgv6uKV3gDjBay~r(;s}l!$MaVGz(*wF~0j9w_gpU(nz+VfOzkxl@-c-em*6qp3IzTh)4Ay`rr{{y?hRzAuP!(O1)FNcT5Y"
    b"`3Tmwnao;Q^#(tU&8F3swJ%j&O8~B_XUTDS9zj;Sm<o%x<E@HcO6<Yjd_ME**hRrhJxReTIE1}Kzk^+l;`Mtj3mfWoQ>iuNU^SUz"
    b"2=P3NRnONXQb?32RI!_~CR=Lqmffvp3C5Y?D)*0JoZE`{fkHY!PNOR)KsujFO<R&IO7}Ho%`r>Xi}AVBWe@<_j`QPPl{xTowmR*<"
    b"IbnlaqPZWc8Er4HtgkojU_+}S0M;v3F$dGYG~>gUUw`=ztCR!1aHZ_d3-ua#GQ)8zerl?`EQw~Ql)7j=)g{1;cSDWFp+=LaWjvE5"
    b"i-Yn0-k#H_oKPKLLz#}cP#5XLmo<3N>{KG)$5jts*dI8cMcT4%x)8Y9jYV5z0q{gpoNSA90I&UKNo-qbZAAM|&-0nPeMLr1BH({{"
    b"!Op!Db_=&gn<Tx4>8B8D*qn7;eH`%D0*}JZ<%`3wv#ELjF$i@e5tMx^_BU=nG}g+Zw;?;p<w8~BP}WUefndLon_h<R9z~27-7wvq"
    b"r#66h)EI<izn`K2wrqZpE^l51M$KhX7G>4HRu5mc3ysv!vvm^Ly#|rPt4uinf)mRw(benvH_H&5FC6p<*HRR@Eep)~ivGsyDeS<e"
    b"?o`K&OqY~*jhg*fJ`+#(H@E>AK@FHP?nc#%x1D-FC3wjnyLK9`Np;pP(qIt0;JMh@aT65P8I0U=bcJ}rIHRy7I1;eN*u{wJ_w}*L"
    b"5BBxqJ2v4SzcAO~r;+dilQn!L7@THZ+s@=v1^QMNl+c*qnR`|<6f9aPnaOTkH8C@+*v8m2ukKxZ=E}3@{NcV8Z+XkNn#k{W76}7!"
    b"X@6<FPtmeajq4aKLfW{b!N+_~w7*=_vIdp=u*)sh-(@kjIxNkp>EwaMS>TzZf&G8S<6}is8G$WckWMbYY-~_Ex*BbpHT&ZU!f**Y"
    b"vu#1kD_xxFx@ZFe?&}WBowwaKdz57cy<rwb^}dh>xz!`p7*IN6JOnWVZt?Zly%p_#ii~jMBwcxtwFO<NO}1U)YEUV}#4ayyRU02q"
    b"IYqdE#U0dVuA)c8pTYufgJ<kbOydsTBZjHo+InkEL-90Y^>wKT({<?Ikb-DuP~$G*<Ea;!BWiPH<fqgr+^1?$5nH`9^;3&ZFc?>f"
    b"Xb%D#Qw26%EFs!GVRr&x3wf@J4vz<5=|KE1F5a0k2(6biOQ_%B)LO&W2=`5`x++i?m{*MmbtmsI)=Nm(Uqy?&BKDUUa)8H#;YZuw"
    b"L1QiDrCt2fUh;2NiE;BV2dCLOqY1k^_P_r_N}t8)4F<bjA%k0a{H@+mE-y3knC?iP@Jgk7gfWTDs00|aELCt)A+20@g|L+u#!-^2"
    b"#amIoB<?OUgRt{|P)h>@6aWAK2mk;8Apojn(ZcWn003bG000{R004Alb98erZ*y~FF)}hQZ*yc{ZDnn5a(OOuc7;=6Yuhjo{hnWO"
    b"3mLPwxN(wo>yie>S{Q|vmIcPZ1fy7IN7Rv0Np3J>|9z6JIQEuq0%Pmm>D|-4^JoOihwC4~ElZFq3~nfL%~FPP245d;gXviq2pQx="
    b"qwI}F@C7&InF&d9NJPO+bVsCCAX3m91f@mt2v=p23yyH}9g+=^F_Ds#Ksc?pQf$w9TS1E)+ql;Qvl!nM8lveeT*123h@8Y^*n!3t"
    b"qeOSZpKMf8La9Wh+K{A1PV(5v{%EuJ@<jGt*4gF*c@2m{S3H=xgHJtwULnWO7Pmr{5QVdGIGL_ma3#zYs>3ATlTyKFZzmMe3=cJZ"
    b"SYyU`l~V~y!Lus-CSq4ABzVlUK0^r%77)(O>k{72s~v-PFz%i>a5epm*vfZ`qo2nvz~s$341XB{wt~w=)#K>mtzn$Og}V}RdioBo"
    b"%YWX%aa+2^oOy#j*|-zpz*Zge)ML`?jEk9{&ak}TZpYiUg&(Fbcqoz3*dA*Eb@I{O$@#fcsI+7}gOuf_r(2vm0ZcRVbNp@OtHCqL"
    b"3mok7LJ^rMug_5krIJ`E8mEHm#cS0cHhjJhgVY$1d*dPW@0e1y+Wm5Q1zBG1Ht_BKuJ0dPIk4)D&W(3q7&_Vhf1Eq%Thj~c&_8`^"
    b"GEX}98&FFF1QY-O00;m803iU~PJv1j6#xL<PXGWP0001VWpi|MFK=^mV=*!^FK=^mV=*!^Ut@1`X>BfJaB#&uYjfK;lHdI+U|pRp"
    b"MY1f(w&M7e%FboBQk(3il1y%^GC37RLKZg^sUs;_T1WfauNyDoMM|?@jx`gLcr+S~M!(R|`8oOg@xT6l_C5}2TF|q15lzc@7SsHO"
    b"{Q2Yivy1-VEX&W5prrZHf5d5+tRhNUU$deJhojLX%!+u?pSQF+S+$^xEZ<^XRe2XAk69j<^TmT!7|!!7&GeF4QRXx-8pVJ?P-eMa"
    b"2Cd@sQ7<Xy&@Xy8IyyfmA7j9dhFKbsFv-FnWJ&Wliwcrwt2Ck!DKk>eDM@LN)1oACTGB_F_sK7BK9V9>EE8G~s6tplf^fGaiXY=L"
    b"Nc!Xpbj()ea#fO#@86R^4N^SCWjM!vB+V9a8YHBQ;qN0^WD!k@{t;kQlytMq$qI%XUrtIAE>{zd9l0kLF9#PdZ+*=IT1=Mlh9*_x"
    b";rQxm@XBbN7V%>W)5F$Jaa7I`=JjQd70hY;I4_}OG`_4IW0nUCT8-fh`$B{LLIZnybOcMX3QO_}qs8+Pfk%Pny?a3L4K&57X_h5q"
    b"4qaiCS&$Tz7q7Dz(2v$Z8q#)0fWb#JJ;uMcsubao?me%4ErucIWJGS{$C*~jJMNBl6}n&I1#kc?Ilkn6ykXqIW+t8<34w`#C81PK"
    b"t4M=oG0%{=q7ur=Ajg7%Hs5@erpOO!%I0W6*{=9v8z!_v*fMEkh-ajIEWmU~PRmuE$}ual@Ls_R*qkPS8pSCvh(Hd8*sTFkHo8;z"
    b"lb=7;<nPIE@BaD)u=?=k@AjAgPjs#ziWZ9g3jCSYYuF+GN!p@K7e3|MNQzvHkRoA7i=wT*v)QbmWsg(y3B(EQRgKp{vJ&4q2`l2M"
    b"{Sku@*Z@g5IN*#+lOD$mwBA+Lh@P;liV|{BUo);7+}8IQsy?-??#Ng*lGJ&4AnoB8wwq{kMn;`ZhnxteG(pL}iY49NV}I}6Q617Q"
    b"85pUt_S&xH>?bz}a5P_qTc?q;7xc;<a8*Igp)P$x$z8@qaR;%tY7-hD5BylTqk^u<o?z_g<_7wMkf#%x=ULuv{gxK1<uc1lR5DDW"
    b"z+No#ENNLJsHm;Yl@t8|L^L@$AsR=RC}`Wen8&k{DFc%~%)yixlPq;Y{-s1sn=?X(+}&|-z#TtHRm~Sb@{88&)<UX@)HUnmo4Yez"
    b"O}cvcX=lrwfltck0SFQSm#teS3=Kk~M_Tk?^@Fqs!ZHThg7Drhrdfi;>*a0LDai9+dk2K+k*f!?%;`GLR>kx4*|0~<|93myO^KW$"
    b"oG_tMpi1bG8J(b6A-<A0rPI|+YjJDJ!6YckNu0AjW;ItFfcKhmO)WqM>!I_VX6Zj^o@wRQF!|$jG7kz=w4>p8JiHi>#>1607{f(Q"
    b"$5L=%u!J?B6G1<@xqGrAn&4Ec;w5lOK8dI)1q@KI0v<40snDW)iQ9Z{u+`!=;t82$NksFG;*%S`=51aM%BOYC3i@HOZuNNII4f>$"
    b"reMS6+m6W`dbf2P(QFdH4$0Em-Wo3pvgjbnMO47D&S*}-<YDAF1QN{OfU;g52*kD}*vwJeAM2B31#%Ht<$Bp^6nnuGj0+G**^;J6"
    b"uaJ^i3}&=0_xM;KKU%EsvgqOF2$Ehx*EIP(ZB<PTWb__rFEbI)gOR{3fCjxFiolF7dedzQ7%^0OOllb*<#Z6*rnl_@v-hGwFB<lu"
    b"kvTT-7H^dI9(z+&x2r5voJrd>CxlUA8zG3dPIM52WgL>q{N@ZB&V&2~Nx}FozI_MIHYH#S*LPmPda}1Qds_y1kR)K5&&^M(HlnRc"
    b"R+?sx6ky-j1iqt^W#~%_#ItfZ9sGORJH<a7VbQ%RmXv7=a9HzudRoDAM&<)Mbe^u{jyC<y6B4aTi^@%wABVvfC`OMaQ_>6I^udV`"
    b"-zN-kKMKlVf?UNcz0GJipaYY1$Jh*nAQQ;YOMWXb$ND%fK@o=D#nyS<u2LATsR$U227?gIbrV|${X4?iUW6S32tKwLM-tW<gVtod"
    b"V*ox-CG}djOCHGOU@&l}Zf|XirMR0?eH(+nCN2Ei0vX<7h_~E{u?P2WZ?I`GYXt??98IY^8+EOf;#t*XN)G^Tp(no(03fMgJ>kC{"
    b"g-t|5b5rap#TVp@N|qnY{jRGh9W_fOgEVg+o9Y<ZRcT`Q;B(p*ld#Mau>3~gE}ZyDVLsSzzMjM>LSgF)_MFLRU9fFmIH87)v-3@D"
    b"R!;^;q3IJrd^ABQi<r&@GSkShtR4Hs^a{*vVYilYKpS%Z03PqhHkSSX4vy_yDLuq2Ta}ZIwz*{4)+$po03|7^yz4JFfV5(OS%!nr"
    b"MMvMiW&?0Xhl7sQ?l9QUbu{oOlbxnklsRdwgTr5_N1HjzRWDNCZ?yNV_Rhj$4nrC?E3gO;AK=@T`PZYtVSDZm?I$nOaiiJfCLP5I"
    b"v+^8y&CQ{WEt8qe3G9I@I`*u1Reg=?J-WK`F1HO%YiX=9BD%py5faUzv^LGiJ5QGm*2depUgJl!Qs|TJHgcbWEQ4~c`Gsp5mRWv>"
    b"MjW_>%)7GOKN*b$PfW#O2bDj=zp^57d^4sJq`3sPotjw1$~<6wxQNuDIU;NAh!9Q6FzsLAEY<<|kI%^;pwXRe#-nYdp2szDgEOo-"
    b"Q@0<-V20xx9}&5OFlH0f#5TXDz&VB`Z@}rZ4b$cXW?H!ouATTS;(yY1rw)aFm}CXiyVY#_ur`OeM|{&VzmcyheX=7%ifSQ9W;U^3"
    b"KfU?zmh73nDA0IF8XGi?5_bs2nmJu2+nSlRIU=CYVH>lC9W)@sTm6K;>JubUTmW;Xut{iC9|yxnZj-jKB#;6qUr-u?Ir-|!?5wtu"
    b")_x@Q1PGGB<x9V2#n`WBv&ly=MNlA#+9s33%SDe2yb&mKpIZCMHU2%OiBQmj5LzK<=$c)|_q|$95!1dW7Z?$&y1x)GyVW>$l#tE("
    b"8wY?s8Ok$`C|^iT+&A<@8Qs+TdQaz3U1zIbw<}lEEY}vcD;7b(fEvHNR{^kj2D()oIvipc@JNIrK2*oJxATs!Gt@r*@ZsIx_%^Pb"
    b"9HMM4!z~fzhd3ow>$d64z9y&teF{#<>8I0<Z!G4Mc%(#i`jQq;@>t0g2fP;F<fNM<!rM(rb377dL|_M^AV&VdWCA;j&FTNHXi-Y}"
    b"AiNie!tUq@up)~fPTTkr<d0#GM@?Sf$68Vx@x)4U%nm067;*Af=38y^d<9bpkGI(pEfzr<y~!VoHV4gM+9zt}x=*I7=#gzTVH#ws"
    b"B*E_MZx`R4zPkB<)5mBwHog3Aw`3|m&A_BjLukbt-;-9FoncX{$3p*;U_F$zFxM6+RitpMX<WLY;R+pZIr!K=coMG>zp6P7Fb&FZ"
    b"4udZ-wx?GjZrDSQwK3f;wSJMUa&TqYh*#emHNS37Nj?P4112xc+y0|xt@kX;VfBGHCtRuk^YgB@%v916If!7~urL-vaXd%8kKTPd"
    b"r<f;@gET28A%JD}-iwDe>kg&_+7Q`He0JQ}LH*`<m#%{ZEV)mA{?liHv8^ZheC~-l3+3Y=r{NYJU8+MHt#ZIC(LDd@^|9;@L*C&U"
    b"f$@^jcb}p|+6dAtDgDvzAcwsD+pkR$z%xmb(DbpKw`>MboD(mCN5MG5X2$uza!v?OJ$ZiSEjbiCS&=y;+(vIRxUgi;yPXvi6}c-j"
    b"@UrH@D#W?5?+Jb%GDX&!@q<1!aR|kN<9tpdT}()CLujjKZR4ueEZ8p^^q0#;OT*sOR4C@FI+Xcg@?-Q;nkDc7JiOFDQA_d9oPs8v"
    b"q^4bj6){MNe8T5gg-&z3;7JyEyYtwX)?IvCjd{phwBu24Jm+*9p;_VdmMWj020%RuD66lE0=eBO%s@Byc~VQbTs>F$I$#9um<RW4"
    b"XUX))^%d3uMUD2uODL{@n%cxfqKY+e*Ko`K$lRp+Dh&q@(XvPIKwu&hp@~gc+R>#1+e2e|{2(OrWb?eUglKiP!C=9kJ306*SYB~Q"
    b"b^R8jy%w9(V&;RghBfC`l~rDF)zk8I+2Pt^wQ+rQ))3cdh3Z={vN$5FiaA4DT@`k-I0svAMlof}z{1K1VyF0?{y7MW(q6Tyk{L6I"
    b"Tb5+GSUh&vRh3lz*in9*qBX>oGZ&AxZpLOWB;l3sa$+}De8o|OJs{!>;+rK+iF0Q>HO`V`68M%PrwI)TI^hc+IWd)0fkwsW67%Eu"
    b"4iTmhPwPYJg;f)l9_O13c>@1uB69;YKsPsO_M~sXr+Expq<w4{Uf_ueL)tLNd;tt*(O~d`Z?$`4>b|%IcGBplx<1@%Wc78#$HyCP"
    b"y<C{OHa77+kz#yyUfj`2^B-TZ6)NX(G2tnbuuKW1%L%Hoq^+$;*IdjrNJUa*!ILn+3e&O|&&d#vd-eu1-oN|$)^&m!P8ZOzITjR!"
    b"Ww7buSs7&T&YtiGIuT(OdFbhSI@pc}K#X18=<mEoh7-9zMPmd+j>$&3!^E;FEX$AjM*F#LGr+Zg2h2ES;jylVu#X`Xz=a-OT%7`}"
    b"rnrse9x0z_0qz>Az&<VsQ<mZlxPiUxoGc>cgdlI>xig9#+_452vqlGN)W~7#2LVudTwn(U6=R|Z5|c_fNYO$;#})|MOh(1${G8<n"
    b"^8nwcFYlGc2C)uMm=nfwO~@}<0OjCH;Su-}n3MuX!WK`UjSZ3?zdyyGMS0pX2ymh2F#iF3v5+oH5Rx<{QHFyQAX~v5jmR7@Apwp}"
    b"`;Js>tLejx41LPNd~G#%qZ&#(J|6TLPV%vpwWM!TORm5Dbly30v6qh_UMJbBGZ>HY<Szv$K(3|txTbDbRwkPZ)GzswHdV%6V+wXx"
    b"fj`F+qjP1Wc>(`>mYp$R!w9Y*(G<OMUtbvJOXu6xo{t=S^ZmO!hH3M2peHIhyS_bhBzWkbg@>=$31oeH=4({V$9`cfVl;ItZw&4k"
    b"%o%V`8^_U+kKY0~Mmb)G8*@VYER6~5zzWkIvGY1TJ%&9E?|nVgK`V=#!hf3{9-0a^I!GbmY`R^xXJxmVX>IE5DGr1kxoWYa8aViD"
    b">tRWFwwaGILNoH4pyOjX1QxXVp;=$c3ou~4CMT6QapQUjb@TZn$m3%Q6p^hky1eDD7?rw4nSx(6sWgoM0S|z8HNItUcjV&b7{S5E"
    b"A;`%`!~-+5`0gt&>l?$-6g~jiBXsH>39`*!xE$hk7sk(YVjc$6<^02H{WWf>S+YB_&5X}%bCEYJpH;GBLH@BqYl*_zP&7Z{oL$RU"
    b"mS|`2n@=beOzVOfSJJr_p1DX~7GE;&%;VK4H<|^ER?;a(LFI&s@L}p-T8m8mgQ<u%gO5#wg|^ITNF$uWFCTxCb{Ct7y75)evP{J3"
    b"#B^2keV{&Js7(4KBraIvEJdphFNlTnAO(nmcmW&BHO15%q;u-MRe_Hgoomn+b#|CvxN2bQMwV--#qoehb*^h*#0P5|dXq4llnLg8"
    b"N<C6{u|!UaVcaAr_}P6G2I^Qbp=zplD%YS13@#M`WOia;La4#jzk9iQ0Xl*m?#&R@pUVB>=XN|Fnpo+f^)s-JkQYJmL+?DTSrdt;"
    b"9Pfc8%QC+ccA+f2<AtMIrq)5Rp+SufubQ0ezh>##Q<lpsHvGWW=U3~GkR7Z`U!3tu9M2@;J$b9lJSA=BHhi?3EHX`2ErZA*jt2WE"
    b"00QL=yUKBvz|5zsvcw!&Azh+ANE?w9$>r`oSOs+CY&ipOK6~QQN#0Gx$SOOBb%l|KY=g~9q|XXZnLN2_c*=BLcgkcv)uEG{dW1(="
    b"gFOo=<9UY|0YHVnP`YFj$HRS;`>-VFZ=<~DVMVNbT(OJ51xorYY-xV53L<f}Y^IOIsESY>>j6R|)W-#UmkdwGqk$V!sRMm%z&65P"
    b"hZ;gahhO7-@r0L?XK@17V8M1hJHuV$>HCrfCBMW~kZeYV`)7^Mz7TP9Up*XM(PnUcAZ?oMC43n3{*-~iW{BDjR_E(L@zLe!#egBi"
    b"uE#PgRm>5%_3HE$U(5X#uEd7N=Pu~z)#{cTUL{&lZ@vy?4DScsHbT=p>o}iG<B|z`1TU>n^oLi6?IU*AP(V4p7n)YTadrrk31`pF"
    b"?e``2w|WS)CuAZf(jRPcYmb%K&lHEAm~SMvIQjPbr(#{X69n4BLWigaU0vqEVloYQfUVM(s<g{q`Kj~I!(^+id>-W4wL6Sf-qjDd"
    b"57E=YBoW3A&#aW!upHfqYqLkDGwKLcqgzl4<{lWeS9SGAz}J(!m@z4`xZL<$(}4e$&xH>-u<m7LPdrmNG_V>h^sRmr;nq0Km#)rj"
    b"Lr9c?2$nVoEeSw{V?9u0)VnU0Ducw0VKDuyo$oL6nhQ7TYv^s6xAHhy%Ms<tp*8Z(>Ry{P`by@EHp1bz{Is)a+Zd|%NI2rh_x8y+"
    b"nD_!Iy-pNCWi^^!uS%QtD@M;%EV+UMazJI6ig8}MzyEQr-2xXG_f@L*jdu7~zfGJR0QUEQ_G*>n?~Cm1p|6R0Kh))NOOSHahVe#<"
    b"wX~T(a!MgjR1icmmG}R;U7>f3yWkCh4m|yq(BQpk8~#6^%xIyRrpSz&VZ=OfKkbdgBY%X!Nk^&)FSw~mnn&L-y3AvOKl@0~v^bSJ"
    b"BNMyCg$}&BQFA<fU}%5TGn3E{jPGAq-S!9hS+`58TSWcc+`YzuSXch)r@!ZpoqXhuGJYMQX%^bgAGEEK|8cIxp)4GZU%q@f9=@tk"
    b"7|h!9-Rr6@N;b)Eg}?eKhk7YkwX}ZZp?mLOj#{L~yV@T!cHg`|He_UuL@Rz#pJ&Y)Rf{;xWmd^U+ZfAD2O?)$!ceEroYl6SJE{^*"
    b"KE3_?+xss()kF{MRhjU17Ct9p^-CSKsVS<h`WX)!i1mvecD4C~9s9>od}yZe!|?cf0;{5~eAEcLx~^+>7e<w@aAcJ#&Tbk<GeR`t"
    b"SEt-np*+prPZ90+O&sF7yP#^Ke(K8h2E|PQBLsYp)?PW0E>jnL>uVO<v^hl;nG5@x48Tsh;DhX7$_Q2ei4vZ;0bApQu+XOYOA*M;"
    b"P|VQA+Wyl#0EVx{UHppG?r3-Pe^5&U1QY-O00;m803iSjWNE)43jhG*Bme*&0001VWpi|MFK=^mV=*!^FK=^mV=*!^Ut@1`X>BfZ"
    b"c8wZqZ`(NXdw&Is0~%%5&DwIG$p(AdHtiPI7n<(j4nZKu5*-tjB`+x}@n!ShZ)W(G<hB74ku$^LXgE(Qzx=|^KfU_T!*`<Kwc-!o"
    b"mb`AoQgC_9-h6uZaDFs>*vN-f-g0?w-IUvkvqq_6mZn+JD6wYAJqACb-fUY|RA1Al6DGOhZB|d%1^`)+Z_KFKwv&MRBAp*kFIn4d"
    b"GI_NKF$h|z2|YU%Vm6X@f?sF6&KDI2igl^7T&{VksbC8v6SZn(CV5^?7{6(Q(X|vUk7zIEGZaHF$;(nsSedtZIK0Ncy+yc&kP99P"
    b"sM&ORCG6J0_*#!c9fX@p+D5M$?5GO!7BJZR5=f+(sGZ7+R#szFOP;AVZ?~XfH%upN)n%fl2OgAprgkuoIq9?8<T9@+Uiky;;mvXN"
    b"(H7pQ_}m;nJbgFm!b#bC@fp1m%(9yvVrmh)2vIG@^p`#-TSRk`e0lHigs|5_a#n1%M)f$NwE<S~iWhCB3U<m8XE><oS$fG%Pgy!W"
    b"Sf#09m@6f&YI~Tl#4msF!0pthr9H=p17QrcwRWJs|9#%hBSy&$cUmC%m6h5Uw3UmdCypqvM6Nas1Qj?u(ZsK0j1zYCsOmc3DfZ7~"
    b"(<okEaUDz!*@9n*nkdL?mMpn%;!7WgKcR^1*Hbn-SWHj)6khDTBvy7LIOw54<UW|!CF2#4e_tXq|Bg@=5R>8CoArl%DXr@dSNKDQ"
    b"b9EMqra4a!R@3P;olW`lFj|K{%SN(9)Gfc_k_kAg=?Of3Wsgp1CfLtxHe6+QHL>wRTppsvF2qmI*w4r8*(D0=qpF8T+Pr6<I#w?D"
    b"O-7Q)ycJE2)@c$C{v2U)5s5aK2|JPstV1N$OaQWJvLSHMG%cwD){-XD>0{8w^l;)iFSaW4$t3YZV&IT4+9ha6F<8g`B*+Qlyith6"
    b"4|_~dO-V5B^B`rCc-F@)1APWwwy||u#K=nj4iZ<yisW>oQGR4-iHjbwB-~oXxG40ZktDxGR(|YLW5kyXDe=QS3R0US1vO0LwFq}Q"
    b"2%PZmAY+FNh5Rd1&9c4DB?rT?hmPP@thwyLfC-m%UO8~gX_<pr0_yQW>6X;%fJf25Hmc%$lQl`Wx?E>D2-nn^(qfYmz>YPe5RLjI"
    b"Y#)KA$dyWFdeu1d#jfSL+)5seFxLle#qDo9c<FL+1zF<TqW4Gw@%Qs_uQJ`kW$+r`k;%W(h&X$Z#Y${+9{ui{+t<>@H^z+Qu-0$M"
    b"zQs^ej`PYzEBRkrj$trjQ<rNU6dPLTrg`zz+944ino8goXc^k3_{tVdE=yC#!d^mwuq=m6sCIR+l1(lC$EBh)(ynZw#7lPm@r_<}"
    b"<ckJfF3KCM6n!lLb1Vc`Gx)_qG{d@a!aA6DG+*;v&FlamorUN@x~H_TeM!H9(EDS8GEK=zh*~L&St*aWHBy0qtJxh=+|qEO3GV_*"
    b"khwD?oyK<-Z&TinRYAA*g^dQxw&vwWHa6s4NZtkHksQ9ZHMJZy2DU+%PuR^4e*v%-s(?bU!rv7C0J7Sy^P(xk68YjOa;XZ_QbEtL"
    b"x)x=-3P=EHTRKGR&ZN_iQUjM*biz|qd7&X_XPQt~q%bO0d3_b_t=j-V-4MY}FKC-KuOhPNhHS&7Xvz?!Z4*$~#ZW@BhGCS1=yk5X"
    b";uiGW4Fw>$ug?t1mdZE71pp1%z!bFtk4`^ITbY}h+I4bJn%&NxLx_uY<khBM{_bRSb&AU$+12`-CSEUQ73^O$^-^4AZL?u!xL!kH"
    b"{Ozht_~IQPBS~O9i4RkOt#%_eHV61F3>2JRj&cgpfvZXS5`|^V9$})AYb*=6rYdH?HyXQx0A0B;uJtDrVp2p^tzR?mr*d*yds<CG"
    b"Q(P3nQ;SIZn7PHwdpxnP4w=H-to4}Gq0#|v?r;(3n_bNLW``>yXi8w>i1EkM;w<E)DvwhY(mO~>pfrNb2^LAyf$=8x>WYY0+Rq_6"
    b"Cwde>cMiG>pk%IY6mqwbGSiOYlF}qVnfAoQ&e7Gf<h3Tz_8hGz+ins&k25(${-@CWWlPA_Ew-?35P0#Ym+$`7lMW&8&wf9Tyj#1q"
    b"@2@<E&p@X$D~8h9lS`z3<AJls$Il4%!ox6QAn1>C4O@{9{2OOo8Z!Um{J$Sw0@P$gO{GDd2faEAO6u2dUyW4bs)2%OnQb?qGENLJ"
    b"t+NO0{)$+17)djcwYv>Zu%VqzFZcP`9xvPHV<R3GShlh2-l6&<jWpdPI!{HKcECW>4yHBTS16&a(jA~vMwv7#xz#33m%Tm-EJ<R{"
    b"$(B`qmDmhKwW+Oo4OiP|qFZSYxz)~1cac+4`bu0Pqu?m>wN3tsD+9<2n<WI_yy7wnvzwxBL1JE&iOX$tE_BM2^%9r=h!4W^q7@x&"
    b"fYVWLq!!t^YtKysCyg8t1gzn(J1((={zr0j_Wteb?CituFW#LcWV0Xse4o90`{68m@#pK;XP?iL^ze{%qU6oMS6}}Aspqc*{`lt?"
    b"3pT;bx-1%VYy+QliWz$B(2m5n?MU?PNJMrdVmlJfjzS|5fsu^ZSBah^A_EJ}L8H7ukdcYl$i%?NR>;&GH+d&1BE1~svAwy^XTCjo"
    b"bMEtBFT;&yy^)-^KjRJZ-7wqfT*r=Ds6jS)i?<ZUHk11l-lEg278Yr7><I5i$Su}j-!8f$w5R`ms6`Sqv1g`L$N8Jy{DqtM%v*P<"
    b"80mB+-ivew7)3e*+ZXAmv<@R371=J*QLP<>CoI>4@Pu`GRKeiQcBYemP$TRH;6agai+Y;)PT?+O3(ktFR;_Fny2GzpYoJ#30HLGk"
    b"mw<dNmf1pLo#Btkz$ggBP+96I76Pc&9q>d1iJm@wV$aUNg9>-RJ-+!EScjonY@uT)nr+>BNv>s2Gyv#QJ%S8wiyUU3RM#@v&qil_"
    b"m=4K)HiG_$;_gu;YQESmu>+!;+M_F8FRHIIhq#u!KCxFOpYYu19%LhKc*VfwR?yWi8>yjmnR1}m$MaXL=`gbG=q|<HAF{V!o;;b&"
    b"2UjK-A)-4I1YoC#&(1t;H%{wx(|Hp@sNvjw>#_txT>lcnY(3et<%B^yywi6L+5;zJT`WCr=<lw78KO0R8+~Q`!Ec1-i=h7gcgIe{"
    b"?-V~M`AKjS(x}n|!02XxP5@9vQ#JBra5jK}ZL;9&nCD}m2m#CCGH)A6?KD94w9!zF#vj1P`s$HRb-ceG>#IkX5Buup$2t{$vz^{2"
    b"Nc?qRUpqarI%uoo53N)Ep*1~NJ)izypB=S!qk5$#FAVmBQ11^j@k69`CXu*N98!MN$3k;KM~bBcvHNyu7m?YK>)k%PbwXUEmv?s)"
    b"7J+6%&=f%9t{8mJhd3BX_gk><aU7O<i_yMMd!As!<QE8q(1vjcodt*8v2>P9wYh8+D=MDX)sB^0De5b>sPg(N4SX1dinrZLURr(_"
    b"i;vhxKuH~V6{|TfS=}(5Jek_97ft1_sW-A|8_)wQnl%Izp_=;0yS$bt(=q%s`1ce1wrXzWkeI%mf?IdFWFRKjUr%ZDE1REK7(MVa"
    b"sy=s69C4%s<Ia;nSWMNhCo~5yKP0#g8UU-GB#dr4VvvMUxlc@Wr4hZwZ{|w#0-3sxwD2dcB8W4&olrnoYEJfx5EPYAnN+4VrI&*@"
    b"2Hv+m*00nZuuVtUQq|HEYJO18fP8K?KqVyh-!rtRvnk4oZMfrh=&crh_5Ul~`#(@i0|XQR000O8001EXIyUXCdjbFemj?g<9smFU"
    b"bY*jNb1!dmb7L_wGB0m)b7L_wGGA?FZEtdUE@-V(YfsxS6#brGaR(A4D;cFw3DFQ~)1+w<NNCffNeopcxdn^FMz#ZGz<-|~jpMWw"
    b"?d4DQ^?jUk@3D7x;p^GQ@97CGkV#BGm&g>IQ4~k;>Fgxke>Y6INGqaHM4PvQT-5|PD=>;SDJ!a`M97E`<RK3Xg;XVFDl}0pl|WL5"
    b"HtmJ;0&jbccUUMc@+c}elM3gz0verbe>7DvtBAawUJ{9L48!?wG_-57-dEC}&UdulQ;@pLx%aA@Pj|4+>ymRdC1oj4$`<6<<&1O("
    b"nnJ-T)?7TmV+4BX9vmGx&Y4MaI90jBKI!glgWKyJk0dv{$LHU1ykY#Fc~@=HP^GSk7No{z>>X7kW$aH2HapNTNv{}|P!oBh<Mzf0"
    b"*cL3f^m5#hszH~$y`wXT+t%dA;WW3l+A5IsE(YNoQ#eS1QfAG#fY{@@d{C~W+huStfx*D+lU|fr4&T$UM;zNq=Pi!355pw6NFd7~"
    b"K7_aSm~_mZ0W0mcM9>SXPtThNou>YU+EScZZYrcv9QbS|QR&c*SOCBzn5={w9<d$r7Q}mvVQniVhRGYNrE{0}VzsemscXUSog_u0"
    b"Ka?7$C<GVr#y3V8Rg_ekbqOE7yg#*S+elVXtWHP+_jT8e!j5BkF#Qf$T!jW?a%e;~FR{{S3=rR@;e5kfTi<J(o4udm!dzlu_S-+$"
    b"cEA2>^xI;KWFhemwm{Vg<~rc+pWPF^<Ftf(K^4CAK6`I(>Ai+B33Zxva(H_36!Wzz{bQmQZAkNPg>6v3D9Zn?|3GItFm^)B^FVL<"
    b"CBSGrUJdO%4)aH@Ri@t!2JR<r2d#hUUr<W}1QY-O00;m803iUGBJCg43jhGk9{>Oz0001VWpi|MFK=^mV=*!^FL8BYY-whBUt@1`"
    b"X>BfWd6ijRavQl3e&;C=JPmD%l4yIARV`B`OSI#}mQ<qFFI*OCI0K4U&))(VN-UQSkfY=TdCy)f-3`niNzpc|Y=J<dyV2;MuR+fF"
    b"ZJ9B<lI%+6*VE|*(=w5vkt|xt=!;?DeW)^HS-xDVNQDVI9gapvVHvZxAFhu7`Qd_v#z<?1obz5!rA4kS3-x^wY9p)ftI(_xwWz-S"
    b"Zt|=e=cc#RdCH2=A_?=;H}JJ0G3BDrc_fXgXEycF%CuOjMD`q;C{IDM6pK96amCC}I*LTCrATE~R;wRj;v&zi&J(YTE;AA3Mx_<W"
    b"KPI=60lU4vz8kRVuWxT|uP-Lksd)GC{QY#m7NtsJk>;^X2DH~iG7GiJ9XAt&+KN<ZS+RS2emm{;dQk$VW1m2k3$%66R-}K{WAHIn"
    b"7KV*k5OBJj<-?FJfDhQo<EzQ&=l*~N{QUE&xPAY2%0@rEJ}Ug$>&yOtc+{VOe^#-~naWsR*rBJpxFjCaO%}DMPxov;&%z|X2kQgr"
    b"$D4Paa<a?dD$iuU-=qDpTrwe4rmPTwk;&2@jgD6qQV0EEXMLD2jMQs60H28D_+6M7*>AQW#abC<WekRy&ATg6p5$6ALM@g$OeIjD"
    b"E?pYD{O)qCs25Fo3|IyvsKqA9!?>lkTGA5x%b4+4nIZ`{oaLG&G7H-J_1SpbOwwJpxZp=iTk5QyN}_lG5rGHuQtKtFYy!%BksDZS"
    b"_|0}?&f97N!`aCkNVO`!&c=c(ng?Z90rBgzFpJ^e#(hQ4(D?&f!ddVyI*N(6RBj6!hD9N>*fZ;pfpFAS8M1JfMa{<8yck0E2)cVE"
    b"-1sv)v`lj=hec@vVBc~vx=(*^MUf8JgNp5Hz*bV-uPj(~Ej8SeDAc1&%pM<f48CJ)$G$r^{tFu&ykgk2*HQNxY9+&1YV?L89jYvr"
    b"kHLcfmW|%L`7Psp_LAhcW;&Z830d0gxx8er*b5f8Q?cV?HtNH7I%{WNqB7}3&K!#~&&e^M4fC!fJPW3&uef)n&J@zl$&VB{RhZq&"
    b";ABAhA`N7WSN*4Lhxxh=lTr?CE*2XrP4H^K_(I*oNs$vRA~#H*Pwbbmm-~#T>}CQuQTrOY*GiGFH-O*l@&8T=LB72nI-!<Jsbv;P"
    b"ffWx<5JT3FY_2y0CLaqJ$|{_~$d*t|!Dh}3ctV$NVs$T};KD(xEkn>HH9^a1F@#yeogLHO{xFAd47gr^$wC9wL(4Gjs_*2^kbI85"
    b";VSbGOQ>*?1Gf!qZ&u;x%}=~PT**hjMiz17UgO=KtGB`*FjUJ;04Tr=SQG-1h=qKVQE9_PBFE_G1NH*qROj~^$~w*X(^Ye5*J=o+"
    b"36d~f#36ej&RlgN;=Htw34jzu4Qq3>)`sa9m=3V~XV#4GbSd#Fl(8cJ(ylEI#o&E>fj~QR9R1`mTk_nPNL1KoNJLMZZViWcTLJiL"
    b"2E~v6t|IQ8djUww#}k5{A*OT_1c)SnD+iZWacEVZ9j{MEqhkUcB3z#iks1sS7ZD39A8i0$mB%W(AM?^KkN(E{eQ$q46reU=DxE&S"
    b"Ir$lLVBrGsg^Fs#hPthCI5`w73!0}u2}o*Kech_}j7Olo0iv%@xDx=CXaAK$A+aSc@vG}Qar^5Pe{u(guq7)xy=I=pymPgf2>2Zl"
    b"#?k;N3c;P2v@9+?R12*vwNGbOZ?^s3UppAE1lWKg!LX1fy!$`EL3hlB@c=~Ix!IHnTCahaLjZ8W49(JbEU0^wqV+0qIEKO>VG6<V"
    b"k%9jqYyt#|eVkbH`L;Rte`K~Ee|_;H2YK0A={$qoSCebJKmjfx&ZpDKow)pPi<bowT7KDo`aTha<eje%07s+}>^J`T1T~Iv2xg(N"
    b")Oy@9#Psg+`q#Vf6akKkZoEvwdo$jK$W2`$_n2|gUqHqc)qO*%rZqk%UoL<G4(#q{=#mUvsKo4Z^3-*Qssk9_Nrcy--dt9RASfUs"
    b"tH&|VWR3xR<WiH0NZBLj6}Z3a7R}9rGCTPT(@_iZyBjHsDr;ir5+G0TgT_&5gY(jE>BRVO0Kb4-EKks#AORq@rs_u-WvbFLA)Ogu"
    b"efGcqx}d=pjBmsA>f;%nHVjXFZaTma`ndxPv-}9LKQd^Br+d{jVP>dNSb<9`Lz7j`sy+k{5Y#~X;7T7F6v_hXJ)pb_h#_3aq)*i_"
    b"D^rQ7At0lH<o<5yuXBuN?6&WaAqTK}eLpCEFOjbwyBvI{fKa{N@&)az;lgx=2bm9u9l)LwadJZcI>+4=P!)d=P*sr`H?@WN+|}@%"
    b"eO5!)<Wle!7;y?zd}o{}g)j2+T@75YR!E@^%If4ZH!*iTM3Mwf@{n*EpcU6#Bv5LDW(zbVAPU2{(Szo`nP+$et#Jre(4YgF6k?8$"
    b"J2)P4Xe;J8G7jx-W+B=W;dBEcH~6+RQ%Kom>TM6Xz(~*~HUh+p2RON(;Pa=Q*ls%+R|um4DnXymJCwE8z6PZ~LG~K3j~AB%c0Iks"
    b"x)=d|hkM+UI`+C}<lhiLcJsK<CHVpGrQojJ_w}2`eVepWN$d()<7)%JEKH)FU|-vl<(42Fxl2vhLf9>u?T+Dl`0geNiUhn6L|TB}"
    b"0XaNqz}UX+c#i2#gZm9-4+zE$ha@))yFz{aq-Ah&DxqX%S2uSA9*o&$66}EBUs;HhB#*xE-Lz7*N41LEZyfc4d*`4Hl?UvG8?Us_"
    b"4My2ES8y)3x4r_?raExjdqjCHT)Wq1v;W#aHo%6pk`HdJBiYS#g><8y5(kF;k0cJn6enBI)B$J!6$xUtE--RJ{ywJao669Xnz9wm"
    b"!;}S3A}vguHp+p+5>%n5Q4xg&fT}GYt@F?u;Bn!gnSxG)g=-l>EoFWeOGEqTf3%WGvYnM=e2=v`4KuaGHg>#6XlH|asU263v@LL7"
    b";}_4f)j?J44>m}LlRT+q(-;`L;kxLa<RRC%sP7k8f>BEd6iVI#w+ULu%;?vEfdFD*!n8>0rl)gEmkfhygGxbP0k(`*J|v0fPEy1#"
    b"v@(OPV@XxrR^p#MBW^_9_c4Qca7(AB0D~Kd5MlEKsuR|kEi6#EV%-5cS8RH~8)#BE`d58Oe8FS<-T8-);`&y6xVpIhbn|g?H$jx>"
    b"E*jkm_R<dLqw+D5g=N9@bfR^x2kbKf2|vCqGmHZN?O$@^N9}&49?}|Nd*Io4cy$hm%XA2AsDQ*BxBKeYgaUgBTIL?-cl;Qk$DjX>"
    b"Ac12{K=-P{0!8?cSe99YP>r5>Fhx@Kc5g~GXu_wRIx7<*h6#kbM7#y2yy|p^_^d_;>b1|-07T(=j$3+kNS7rfpfEzCyIV)sZ0U>w"
    b"+s^~2H-Avss}Xn3wUeQ$b9}pHZ0~Q}YF7EwoMe$(Ia9W>LZfl@Na89eB>_qiahVn-aO?-vVPtkZ!sk-{Tek0QfJETK>;|hB_Qd<k"
    b"c%cEo9h6bC!p)5>+dfF|WvA`Ovy(bCw{9=bk_}dc=WmN*Y}D)Z6#l@1FkJ|;n}C#}G9kEsQNv&2v`fS^9-ixaXr(fHLn}cn4ft?@"
    b"V#h+nc_c)?wR0H8P^$fwfLEO^7}9PEIra~8`1{?NYkqNvPgf>S))MjgN+!ja->58uqD4<rYkZS(4-;T*en6Z<p+79_U7p~ZH$4z6"
    b"a`<oe_e=NgbVzpnp!mb$ujE7ZG>5KEO$Te(9gul+)HuNrIswQI$&JPk9k~Wa*QMl@pj+ocri?K0Q37d&uxAC6?$_MIf+@Eh`P|0w"
    b"=P&Td@yMSYj|+8O+Hf7}alj{+?<Z5t=bz56KD?Vu@2d9x8SYp!d54!f!FA!4t?~f7`*b<=mGENv`LNDVbib47=bOKtoQ&A*`?t(j"
    b"zHRRAXEzc<e^8JK>W~f`5n%?5%<3!PhPtr&xo04jXHH4HG6`*^bAZGAQR1(}+c)7~dI5<^Hr)WcPA8Ab2GujWlL^NEKTt~p1QY-O"
    b"00;m803iT(_F<eI8vp<fP5=NJ0001VWpi|MFK=^mV=*!^FLHHmUt@1`X>BfWd97UQcH2gh{;#L#Mb0FkMN%XsOSUG=SzDGJ&B~Hj"
    b"Qk<EiXmLQGNx}jFE-t!^R`0SuH_wq5+pns-fd(&<eKI_WMKrprtE=nY)pQ)^tV~2+q`|c~JwHDX{qA5Ojz;oM_(>>kqEM#d?BZAy"
    b"=|mP&nTaw9@o$<)@mXe3>=$V!@?a{%GL~7_ah#2fXf{u?LipKa?q|8&7-#8B1Zf=0por2W7rMhiS|)|eO#dLiF<+;CK8>T18X2Ka"
    b"k*0AqZjz<td~|O*f63Ftd{1*VX6_dRz>N5WN7E&f)weR4S5PpaysI9{(L757ndeo@ef71Fv-voR^}32^Ce1XnG)apziGmIF4ik70"
    b"Xz7j8wD16NRCPT&J-uiH7eDj}RxS%erWuGPF~ZM6(>atu8cNRx`EI0ln`WUNn#r-uWD-a(juMSf9{5?|&7!QD>+PGf^S1c;@aV(O"
    b"nDf)o-w%(yPiXn|=-tK7ZIP#C1_+s-(`KxJadh&x!-I>X(-ZIP!`qFGpAXLt#gOUhdb|S9Yjrc3r}2$+TU}a1Qf!?6^7hl&>A~Uo"
    b"x%d9~&4+UgsY%;CI6HiEap;|#dcPi>ygU6>L}P4VH}OHy;ZQh9;RqS$QuH=J{x0olH%fAFgWChzMdlJ3dM>dg9A;N90#i*gzmT9$"
    b"5j(9`y&25teQ>y5)jX3-ZS=#id0FIbaRas<M{4lK#`%Hw_W1NI5O>C*@9*vHhQV%cw7V^X(RjDFy*KW^+#T#~Z|{V`-gvzCYIoP!"
    b"I6Z$?joR(Ke6_c?ht9h@!A}3>>+PVox6=;?BRL49zw^o;?D>P&ubqwerzaQHuznc&+k>6{-gxKL?(5yx<5&Kx*P}2T?C$n^JK-33"
    b">~8Pvh0ey=;rTDe7vB4$!{c{EVAsiroxHIuf~nIMPB1UM;64D8(UYQ4CMOYXw|ARCy!Zu(1i~dDh~yV#?h%9G#fDh?IK*q-s2q<Q"
    b"<284Jo<1Z!_U6$YHjmy^P1$7Rk!Y`kx-kC=lm^r`y}?fDFKJoS-v%q8f^oc{$YSajgTtvO_Su^U@wGR{R;Qsi&#Sk^&D;z9!e4m1"
    b"0x<Q={n;F3rJgK+Oop5ODjGDJlQj9K%+l)h3h=k+>B-oi=io$8qqVWI5y~-hCo5eKnqmeW?Y8!L_zWu@VEZ9JGP#LBxh^!e>zo{("
    b"l4AEhp8w-~;E~z^EE=#v*hu9woc#);44TUbI=^aFudwPEueb+<ugtTpQIu>^b64I;r|MYYZ1)bbVt0oJRIlq1zzv#|XXr*b>le2r"
    b"0DxMn{`IT<1_d)eg3@@8Hz#TF9!4fS%(66d$Id508DM@nIJ?;0u`F1Wi&>QCQ8Lj6?tu_}bn4Y+vM94eT$0)$yjpDw5g$B|=Fy$o"
    b"y5a#rnvA1KnaOa)j(k2mJ34-IaeBt$SS?;nWu~biToE;x{&ic+q6%wBwqD(Q9!G`U&0-o>X`?tDxui$iLf*|`j?qWaj+h>}vW{ib"
    b"GP;LcyA`Wwi`>npejkJ+K;j{miAw`pkH7UCERw7gFxq5jt?pFbh0#Rj1={{?Sj}iL7jM*OKQ5)&p<fcyO?xHEI*A9yjJWl&Nhz92"
    b"FVkrAF|>xO#<gKP^CC)oay;}>Gg#9s%(2=gUCf9|54RLSNwN(kCh`4zN<%NzMvuWeei%aI!g5eY5hX$<<xG+Ra`jY~`<?!k#iW|p"
    b"OyVvXCs4|z(U<-GtFE&4uH)xH6p{I|q(b%D?_Uu?N6x-O++1w~HTJiui5@R|-0M~Kyv@(OC2d3epA?LU-gfTZ-`~ChhmN9&!;tkl"
    b"se4||^o)NIgO|H2<<Hty=P0@H<0us5x^y%g>@a(rFqVRL%#t-l<*q-UL-{LYc8G+;QEsc^Nm{q+%J=~h!p+c}`j>!^DeeQYdg{}E"
    b"|K53m2W=K?AV~8~imAra;;SwjL9dW^knZ0Sr~4(1YRonTwL#!WJfL8PW@8Q4f(hsFto;}c9{EM?s01^y#ctQkMH}PE#2-;>Iw$_Z"
    b")KEf%x!wS+Hv8hoq1~Sz`!9($)i~}4R&^cLLccn#rzm2!?+yN7Y?1j%4&$#Wk&egkH^}p_=louDtjAV&6cwH#Aoimp`aCp`{wYNR"
    b"SMC>3U{LEG?qv|}x5c0>cGw!|ng61Cput7}d+xd*#gF`!=WNlF8uW}3%E38s5M{Myf-Dr|T=ec9teN)j9)({}qu#9j-m5#KrLdP>"
    b"3K25=8(fp-;Eh!#+t06wY>cG)O1w~**5n}*UF{ed>0d3zCCJQpt`W>ly|y;PX$zNmL;UoU0<K;H{P#Tbl4<MNYL%Ff4Z#}d6_g5h"
    b"4PJ9~RKQW)_JSBXyz(}gwJR;G+i3qWS1^s{`K5DoLF1gOZuMRn)I#|hrjacvMFG9Lm#?)(@Nc5!E`9D2=q{vK(dPu=t06E$hWRJ{"
    b"qV}4=y0gnYK*U{I^L91ndjRhDl=-EB^ny?TEPmt{)Ic4_Hf<jqMHU$9B1>aup8>Ly7_s-sTG)Gu7iejEhYtIUpy*r{5%C2&J@obk"
    b"*4f`D$=Kc(JCD3}!oT&X_X8d@Sk=3Yk}$n>Lqv7~oR0f80{g;`^QHn(ZTpK1QjzU8DyE_aQionX3riP~ywmD}brUy{w`8)04s3{@"
    b"Q_v>;Sq)i*4@6~HAU8{IFCCH=a=NctY+cbtau1N*cTrHBfhD2R6`a<RDdQzDm`ZS*D;6D|Nx8VayTPE>3rH<ivuZAPVDb9c=pR+5"
    b"?Vz3l6wFA=&HOu8p-s-k*e~N^*dsMRfDmv<jlU|`#upQ9D|J_-b6TsS@1-4?T`B$aLTv9LsBE}`JaL-`voEL+`B6cu*w5^9G%I6r"
    b"J>Y={WueT)7_rTi{l&IWVZMG~OJgyELZ&TdU>)*jZj5F5PMn{95Go84BZ*C(<X{s~Or?P5TXf#MI}jjAfj)!*!Bw0DisL`9#Y6)l"
    b"`<!6^N=^nrZ7`6F&!6^sy+K#J`P>&}4xYe-1KN3dt6ae_143E1(yLl!=%KdGxMa=H-@(@7Z*M?ko3S_#ITWk%3JRr*BXNFwcs}Uu"
    b"9*7Gz9(~BuXHI^-1;^Y*AsGHZiL2o7TG?HN3x$H1dO?$|K&#PP;kZ3!9Mv1LtG>>W4NZE?HSTT>PP3I4v!30sLM$~qkduNPFhc3v"
    b"HvEyY7<XPN`9!B$I28-A?SUKUQ#yg&F6=^6%Q@6kz3a~Xz`Q6EdI;;tjvc9?sJT<8Z}Lm{v_Lq`L-yahGdZhA>5Ne`ee{Xf!U0(g"
    b"uB8$~HOK3QiYoe9ae7O$`U*X={Gnl%^t9SFfgobeW+Kxx&jZgaVfercsbj-OXqT^<i5$t{MOI2e6<aj47k%{Ukek!8SlKSKY=~X_"
    b"s)+(9Q9>Won&iX9WL>TLitN7W;ge!E(T>4D;k3Ur@66AxW!4ri{ES6}#_33PS$~t9a(|XomD+NaVbZ4(h!AGM{bw|H8<{ZdtUo8K"
    b"(xyaouC^ULnXs)@mO~KtYnO_UT<#;|CVt09pAVHuF*332MKtKGeELkzQrLI$uI|~O*m$lUsB%3_Jrb}qjvG;e4Y5tjSO+HNBupcj"
    b"d&wa4XaXheagVD?lI>P|dA9mo{8;=D>Cgx+^@Co*qj+FwkBEs@BiS53hAEk@V3ftJcz^ch<2UUE>-4sm%4jkL?NeBm*uU2)xv$$5"
    b"Ceb+aXVPtI-FYT&B6-`L&u31nkxpqpJ@400L{Ze~{fi0s@#E3y8cDNs{?jzAh$8QTsh>>bih1d?7~ASVs6q0}{q3vOqZfl;jN}27"
    b"tssAnA9mIZUQ%WD2VQkd68V)OIibBG7GDV-6p`~nxOJS_7H6>UaCZ5LtuH#QN6wi0v2*b07ljLCiT*scO_cgjA@jHxk0ML}_(x~`"
    b"##PEs&7|@ct5-vxCYvFm$=7W+eMXRi>oq%4dp(y>6zi7&CwX(IL*vCy7*Pb0v3IQ<tSUzAL+pASsP44H|E%aRP#qBC?R>oi0#)W0"
    b"Xf!i91jT&)35X6}X+8Ppm0i9@;-1N%D({anC4A}u9#Ga7mT*q~NIlg!f})QXWTR=?SMKriT%d!7Vb%54hv_HACl{vQYh-hkQE%%("
    b"ZN>C$W#V&A$hbDYbg>aLsMVH9JIwrR>7}DDSby%SMOXO-o&c`9n?Y+M4#s-jY~+-4gxpdfr~*5PAKc6T`r)_ix8!Q`w{F_{0gkc;"
    b"W2T@JS~~9}$1!%bSwpYU7q+}@@g*GrbF6kkoNMyyFaqo`4eL{4PL&UKdO8_&O)oDU`a(Im&Vj>FEeDcX$Mo(qIhy^!0G1hh+?`!J"
    b"S2~pW4=Ly3!^tn=Bf$KSlXSruhrc%S3!MZIevo0jm?CZi#(@t<SOqdNxd93fFJ9C~7MSe#z<YCi?CcBYz<I0#4bm6SL=%Qoji`cX"
    b"sB*NdsTXp`)(|acuI1&%h@%F<j47!`uRSwXCnB7Q<&LeD3eBF*NS_^b@D{oQP~pQLzbAkEu5)o=NpZs;{|90oY;FpKF!fnd<IISc"
    b"sd>aoCDbd*%B1F@U@C*_+Vdy*un?@=du#al#k<pAF4j8xM#{is?PtCH<#lgk-ABm{!ZV*r0YXIOBwIz!tN!DE4f*Uf&tpGn#%Z*~"
    b"%NNAf#J`;|yYHZhS-ivSNlBMA5zRAE%vypFD-ZF1yCMOlZF=om4m-9Sww{~lYa=DCdf1t<G!YR+Yf<J{epVVO&}j*sNhJMLgBz7m"
    b"OkRIYzAuhZFctOqt5Q;({5}bWN|kAqVDTYCv!gnU_DovKmV`n=H8yNRlu!9Avx%O~C~!*{f)Wto54X3)Cxn^^tw+r~EzT4eN~t`-"
    b"!q`<u;=QF&<cL~qtI{8}T7qt8EyU|w1h|w(VB&nE*i~HiT(JEN`w*5I^nyBM+`GAy*RHi)t%W`-T-w_y&=;giRyz($R+(eU)lQ1a"
    b"IimX$o-_L)c5M$;I)tCplX6XrO<!O``$Kk4C!EyE7dX-WD2}gs@>#{|p5F<|8jCc6b59!^OW1op)zxGoTS?JPUPN)sIcX{cpu{6_"
    b")6+CDnXvV=sSs6PF89^nZbnXsJ7S{*<J7-e3&G-oib9)w{8{-XtA-`=mdrWZM#|Xm7dk^*<t2&ljd0QVlM(r+7@LlxF$4iG4DdMD"
    b"$JR7S%c@U!Tt_}&_e8Lx=kF@-jE)i3#}<5Cs82E|MFP5*@o<@J6|@!v9qJGi@uLE>9y9tpqxT*d)Z^9zgR0eDThH-A^m{$AwWX$7"
    b"kJNg%|4$<V1lG^nfV>0q@+J$W(TzWm0v_@ozlVwg$sLFzndEC?n}&!ypE!6bLVO}-Ul~=*;Pv&o{g-X=wAo)HI67Fj)Y*jse0Vp9"
    b"BNVR3hR+#l_a0H8nfd9BT+*M-35|7vAJ-CG%~&P<&1Yo*r%`I^_@_0N>3bcq=2bBdPp>1Ma;^^Fv?A9*&x<<Z8M0lj4iruEYA&ew"
    b"tWRML9PDTu1&W0w)o1?kJ5|k9{HAJjaw<tSWk5x2SMuPo!ccYi@BE%}H}g_gc=8!>U3R<BTNO{Ck7=fSUNqmz15drGzj;ME@8&lu"
    b"qe4l4U8=M+mflTdLTQaOYd$T);3FjR`L-;G9Nln_X2Fs|qb+oeYO6v-pIkS4*YMiH6sVd~mLN7nra~EQur9az`@Jin&U8Ih5K5=h"
    b"ZO3e_nX9V`HY_-*6zN;5Y;+dOf}=P2JMo_-{2r(h%E!&Ii3l<xSn?={3OIfUPW+sb)qn;A=f}7HeJ=jpebMS#MSh8tAx4TDKa2S2"
    b"$q-Bz@TeSZwJ6H&!0y`1YS+}s<m3qoX~oj0NV7JyE?K4m$YAPc9)z08o1AvV0L`;7!=C0KU_~J)_n_c_9Q7h|Nee=K!#eXpvnr~g"
    b"GMT<9hhTq{PWL*e+oCh`q34HG({uwx`R?<vcX9Ob&^tIixj6j$g`;=k!@+^6pX~3702?7^*aZA76I}pKwR_?IKBbx9M^(qYTxUj>"
    b"Y0&FxU>ESQ=z0OG7Ip5M$cQf*a6d7I<6LIcoLVt9B{rg&0-j+*$d@zc!lbFpy4*{rbHF~fLk99eE%;G%fZuSEl$)FVJ<%B_X(ujH"
    b"=W0bVVU>>L;A0)+F(3{765uE<JAP;SIM$o1#%6Zq9ThnfuALxI;T+Y^ws~9V&n9#*mbm%h@Z|99=)gOB^Kn&#gb#)yw49W%)ikjG"
    b"s@Llbdi_0yQaxe9&71WQpp!b-kTPZ%jZ~Au?qe8b_~zD}I{M<Y>_pWX(026tE2ut(u*7Q+d0}nkI(SD8{9u<fJYhjq{8(D%H*qoj"
    b"@cLO4U$|UpOU0%(40fNXkxNl3Q}QQ(EZ;nE@zn%Jt+qBq&mv6P%U&yAi7?6odLzy5yIhU)9H7;ADS*>fJfC^9GA@+;|1;2<H#4^U"
    b"xS)JR=Fhl#epHUVk(~NBQJQ_jEChZU#vZgl>`lX2v{lT)+@k}iWCgl5h3p*aw@ug_8_eg8!CJm4I2wwEkgRfw7OT#bQqaY(kTwQj"
    b"`PhFd`>Ln-+8nD%U4BiP)%5-POsoC=U!D_fBtM^WzP~27*9^tJ^$0*&COGIBoi3`F*<DQHlgeL9=7rAn6%O*K735X7A=cl7sJ$Y^"
    b"pTIRN16b}PwT_MaLOdww3sv{3QAY=Svnr5iiPC1>S(MFgp#z?%F}uk<Q&vhR$9C*60#{GTTc>M!#1tMWPb&R$=^6`(6kiM6GKDu;"
    b"lm|B+59`kFZ;cZMeNAFW&6iG`!u79cIWL_n*I-%E6wTde1``T}HBQx~jk=J^qdd~n_0k7YygfRBA1mr%;zXwG=%O!7bU?MCG7zy8"
    b"RJu`S05gY@>>4_Ap;23S<jdI?^xTSKt@<p+TuJO+NV?dDt$Ak%?!wZHqr0KQR;J_dUJR@K&^lTrN-?-z7MD<&t3ULrMHC<VJj~;_"
    b"U9f@E9MEv3iI7wg$8W4-k-CU#3BFnDWRy3dTZ0;NsCN6zW#tLtLT%mpGRbCz<a3GLwK_$u{JG*v2Cu3?IV|OhCdl1`%9_!&QBJ!X"
    b"Lh?P*912T9;_wgm0xOhrFHHGx5j|pEU#b|lx+d3aadph{y8*v6HPn5NYLj`^C0N#Fx*jDA2TKr_FY$3ls+8`nE*BC@FjihKT!H<X"
    b"3yWfHW@{0^lXvnek|e1|UJ6AMRS79vS87xBMs>yX8Y(TKvue;&i*`;<#rZ!@4jk=$GAqPE*wr_aF8kWy$nR&PG_Eon&D+7v5+(ML"
    b"njKWxw$eV65v`Z6`7GT%cIh8o_x~bNZf(@&yFJa@Pf&9*Z>HF|aFCj*r$)ESWiz?C*aJn+7pz>a6KnHbqdpJxXb@hv)SUV~8mL`g"
    b"3U`6JzJxad?HH0OU$cg&dR_%ACylQfej18b<{bSP1f=*9gP=O1n7)r<Ke$#AFGp-tZKO(|sfsJ77gXw-COWZ@!84)ki_e!FAfzzP"
    b"jMQa^lG1c7yS0DSB95Z(%F)nC5l^916^kzm^G`pC{($&vr}z4$$~O3Xt7=#s?$D_sF_0?gF(tdyqBRSBwbTbay47|q)_f5yDhYro"
    b"hLTL^{#iA^QXX7~hc)Ug<~1%Xjk+{Q#Me7n))=BTZ*&iq52|cBEZ&Z-gr3thRp*5YdtF>l&X)oELi9aoCi<U!T+?2c)iYGdx5bCz"
    b"p<1g$lyLU7GIxv*;pJ0*@N$=~bTpiZO9%eEd3j|IV3iJGW_^xvYG-Q0<ItuS>)~23sjlgU=%*b7oozBIZQpXXYVZx`qMpXO?}-Lu"
    b"WgAyIO-=p3*$S~DoHYejrx9OJT<xkrJ<SlgM+LeWyX`R3qCp#QM{Ow@)E5iBRjy~7dFpCC>Py%_Kf-usRK8$ic-AI48Z|4Ti~dH)"
    b"+LvhPj>`VC_i8Mt`bt!F^`4^#fLL=?O4G}Ru%NWHPS!G}ZlOcB0;DZ^>&Me|eA0jzaCtd)zEhRC`@P-2KRQ}TUaeJ|SL@+&X{#z4"
    b"X2}MpdMxRf$d-7UHgwZLt%uNG&^$GtNRpEvg%0KAvbd@S3}fN9`9hW9dR(HLYq+XlH(yoMs;l+ZLh#7frt*FR$`tQ@3rOB|_;3i`"
    b"sicaMpZs$xo9f3_{wg$s(v27~kCOba05+q;9l;!eXXCS&ljV`bCP~VmZ|UoE)_nX!A|Bu0B=TX-_uxy(Kg*C4QIyqCBb3|O^b}Nd"
    b"N<XsVwCtO%)Y1*h*&IGN>qn}-4G~KW2dgf<>coT{M5<wR5NRDP{kh1oj&5ex`0nZ}COV4%MMJ*>aXn;0d}9=)W6cgzrGp@{<E)6C"
    b">ZrmbfR+x=>afRJBcBLRcXeCG3Tm_g`WJ@U_4V3&Q{lPph>ohNt?hoehACmia1E%e5EwsGjY&YS*(|Kn%#RkYP~27KQ*|%HW)Cj-"
    b"QIIbcvtB828h~Z+%JV2s;(6?kc;3v1n(=fAJOA)drYghvd-qK?fnS;wpZE>jT7*&2oX{D1@O}c%Ygr?^ei(Yb9^yJ?+rZJq{ag+|"
    b"`KpFLo)4YFJFH5bVcqbrCvnD#sL4zPLr0z#%XnUnR9@X2nXjD8Y~`xSPRHXYh@cC2s*YcVoN2&T{O#!ADWDZstb%$XZ!I2VA3dGq"
    b"Dqf<}lPA&bbgCbhVZdC$uizeVk@~0%;k0$dJ9Sx7Z11Rh_{2DTtE?@`B#veg(TQ)8JvkdYUX&M1BVaakD_2w*c=}_!kyd>}lV3dv"
    b"muGGZ#iB#ldgxSeZAp!4IY-(^X>C#6OPrK+@ey!JK714x*FyONPfvK0ca%IfC}-A{@%;(DPiifrzdj=|lZAidXG4dtoSs)$e?B+&"
    b"<TDwovpqyDKc7=_kJoUY;7<_+mBrC$>-$<7d;UZCTR#dyPhGY94WnlQ+`jUx>7uROm41#uy`ldtMWbetDv4(JO3ccfY#jb8Zs8--"
    b"SOQ9u^z~0V^eRdh{OcS%n-SXjXQ|Z9lCBZ3r5Cl`sNOV|N-Sa}$fyp3nmo1j>L;aQzf6K@U6rV^gXj0q0<%N7xUTBpLX)?}3r4uz"
    b"pbn(3r(2ZX=C5_u&jdOPV99>20k^$lX#F(Y{|8V@0|XQR000O8001EXG6kn7_y+(0Wf1@XBme*abY*jNb1!dmb7L_wGB0v<ZeM9)"
    b"Wq4m=Z*O#8aB^>AWiD`eomlI0;y4oj&R?O^eHeQO9Gg6V?C~L+kQw$iAsd*Py36HUvMhr(eyt^wu&MdquUmcqNoJ<%s0!FptKa?W"
    b"Rw$+CS(39t5WNy4iz3M-i^(()Pvmy-8)0c^cCJM>o6paQOtmQTLclj+nnbctntYgFP6^{&DCJN}I~|$iS)mClmcUwxPE=$G$(dfo"
    b"G9dNl4ZJplnQER2(LR-FzG+_6Di%-eOBv)vhSHi9Es{KvvFLO@PHrb;Y?xcVk88efJB3hLycU-2psA_u+|FhTAVcbUN!@w(o%!t3"
    b"?fJw%pIu!|7jqzZ?hyD;hn^BDhOQgAqvKGBlhN@JI~+zQ$Nj(!LU#x&-mzeT=emq`t3xtBkl;rDPqk5aelX&0$Of+Gov=gZxqJZM"
    b"M||V~7cul04-X?gVxzatn<r$#qobof4+ev9G#U=wa46h<6b{5t93Kq^Y&0B=f}s~4zsaPKim!WNutZK?ga)t^@8pnk<_<^4hf)7z"
    b";CWF1tO9Rz;<3TeA*%DW)9HjFg5a>w_*4mPmATTekl3e25{G9kv(%4bwp8G{ZIqnz+sWBt;$P4FFVpLb*%u-s2)UE8M3C{A&{R_*"
    b"VkL-cSVdW3lBG+;Q!cm`q0h4<ks7j(?1#va5PD_RI#h?_5OQ-&8vV$DVb&7Vto9V-E5RT9tkij_tvkAunsy28ox?XUu_~T6EEQti"
    b"GbxSxA17xQ^uF72{^3W9Cp}&irRcWqGTs{RJI{7NsLU<9<s8Z=+SeGW<GYID3A5EpvmS`;Z5RG5rO>VZX6eUP7!Qpv8ARy^%D0Rl"
    b"$hEKkHhvXJ2r+5|m8r`j<yk0B_cSP&gnanS;!;eCA_LRtr?g>G!IR3$f(x*lX@OYuTv`8>Rw`h|@2A0jMRuBq0Fh;gkpj0@kB;Us"
    b"Mc9CRN0K@eYLfyMDv5k?*-?2cwMALjmIYBV@z<h|akd2CdiI@rU!67D;>kidkxWAt$5uiAyK~n3lK;%#lli~qi^-M$d2&1bZT5lO"
    b"oGm^Q3pQ+wbE8BTIbBtnfv;ncTD1_H{DU01=;M0fuIJrj6e{}=!<U7LnWNTp>-bkrf93Pv(N9}97==Oe+U0*Izn84gr6M)pDkwev"
    b"z?Sg9N}VMjlY`wGhkQmCF%2rFLWGKhg2$}VN!7dp0YD(IUBn^*gf^Qb$-)x61x*P;-oXD#B+jmv9R<tQgV>B?mINUq2sNi9&9r%P"
    b"L>j6`2`z&9`NI;OU^f;lpxK2YD3>H*3c4I<4oa*<90K|<uH{-F4Cxh^55*V=hkR01_mm-Ypo)tEePt?QB+X;Sv9%hSHHZeIFU~Kg"
    b"mow8{(Xa0m$sSX(6e+lc6V9OA$nDvc^CETbu*gk|!(0V%zEKqtC(4W!m<TPb7CQDJOAB^@`~JF*BrogS;4ZSQO8`&X27(PA(7zU6"
    b"rEyiSrntJzPTd`NHAu9Lp^MW&@(4>^0@YAs^xjER4R7?6ZNsj@5{Q(qkQiqI#6BM(-9oiZCkJonEQ{4aDzZ!|?wd~Mn`2JCd2GVV"
    b"^Afn2<vSW@AQ`E>e&2^3dT%uf*VKr4c?RVIhk(EcE+Me71%2LkUAIdt_X&RC)jR3hZ7pt3-ciJ-QqijZet}N-&zsrwdhx34Zjp1+"
    b"qTS6#uOQt;x`aG}0A+a&MOfDaW|A4Ywt`N{^N!SaL7edifLrjU%F=iD4JsBa@s<2bY~67A1?`7q^XJolPiPh9w(5awqlL22{Gf!s"
    b"!;-txhRMB6-oMy?NFkATDGWQTwRT8z76Qwb6`KoLfRwD*STIpW@@Y)#`1KH{dZ1SiQkp@rC%MTXC(8ll=o7%8z@{P7<(QT_>J2M8"
    b"=-^woDh_yJ(#A}Kz+>B+pj9c{X=osU%#stxl<reGj|B`F{=S)J$KIPMu$G}he=?(L-5FrW5$ReM0JKX;Z)yPjY%#mVw!3a15VF&B"
    b"Va}^=ES^O55R@_w>6@*YzK4>7%y|D{at%z+F@WEo?EQh<`iA8fm<A%ISzHN#tm;*OitjI*!?*bLu0mPV6UUANv)~VE44G0$iycVW"
    b"0uk)L#qy^b4l0%{zM(onmTAAjS)S+AzTbv-e;BGm(5)wxYRXbNgp?S=pLrHVG2S^gUtG*SExH8D4#~WsYwr|g;)i9D?<YwB%lkR<"
    b"awdE2l!MQ&9BbF(n#rQ-xshjodldWsEj!#X40>1zH@tCcVKwGd`Mo#2)s#Ea+y0D(103XVy2QMfre{b%MAjvNjg3R3Wg@_0Vf_Wu"
    b"Y{hLm)7z$5F=QXy@9}+O_G|B>2c!nZUm)R0B2|K(2Jpl2r&Y-QTEWuK^#v8~wa{J^d2T80PKPZf;wOhijj($*pTBVpZp4BhRVLp?"
    b"yRTrk)NmBu!b(S@2r+8@OkTF%h(04P7&LPAwJ}YmkPsy|vk=kQ?j_q`kwd#?^1|rb(0sv-zK`A7_f6mT{e;QX_v;p8?kjjBYOdqX"
    b"S+Oi}qPj6VRwy80WsdU3z8_{BuFN|p9UM_veZ-<oj|L_5CKuxyb5nx>DIZhwFM_q_^!v?pj;NRlwH?~apq}99cVsku_)Qs2aEzQD"
    b"E5XmxYaDieot}S>X*H3*;&&|`v9%bF*2m!tjwUr1^Mibv@@NJfTynP4j(OdVJmwYWp3eUOP)h>@6aWAK2mk;8AprbPX$Erz005H<"
    b"000{R004Alb98erZ*y~FF)}hQb7Nt0bYE?0a%C=Xd3{!GZ`(Ey{_bCKV6j0;WYw_~FAL%UN$NHkiZrN$tVJ6Tv_;!&B~c*hw`KY7"
    b"yQ3t_4web9Me>f%osM_Ukuf%07uq;*a|wxb(qt-E)~N}6{%|>hiB7eFu`m`ERwgjsc+F3v(G?uU-7Z`_9Kl%TlX=V-YqeD7(S(^5"
    b"xJTCWiCxyixv=w8jqB+TtMk^>=nM+sNC1`K4yUcwUpMdWuOqk~-h8;ekKpd+%kU$=8^Hj2r^gX=`}lX%Kj9~x-&+?~_csqi{w0EH"
    b"^mRL`V5(V(h8QP(gg}H|w}XT3aqD_it3HhQ$D7+BS?ZofaN4@O_)L?avwrWN2+C2XL!(ZoUZYXDM(<j$)2a39wT^$n*3IpoLv-uY"
    b"EysYD272A!`tSOr)H}Jn><`0MtCh$pSiLY4$&IjhPQlW0J)K(V!m}3Oqo$B+2OT&cz*Yw5;6JETp~nbiB|M09A&16j6R?L7RLa@H"
    b"I+!X4E9K@Y2c1huRW4cRw_A}FskG?ic;lonMr?voA|_5PB?%ade`u8lW;TwU=A>wYUIc8cW-NpQ2zHMI-oAxY<^csa3}K47h8qD*"
    b"`xTE(4pb%)2@&dZ4&ksie7GYHO62xduNittSi+7|k^kJoEu~&aj%>&cBl4LH%7h7<Ao{YPKzQdc@^!{h@HZIr?fmdX(#aH~?`?0v"
    b"$k@6uR=UyHqGwLF*6_yw>I~fzFG(D1>Tf`!Yy9XYLEx7<DhE|5g@m=u@oL{5<{P-uScz6S33iiDKv}R7&)gvmBnzYR87!qirVy!D"
    b"h~XZY!L2l?M2hqUn3YHfey?7*V&N=ugajj<zz8PbG$e*jlGp{Uy7tApE68*r(|8Z5%E4H!oy?P<Jcw_-gY_By4ttN`e`<@OAnkzS"
    b"NYxR-KR}c7b2#$jr5|^z+(5S$Ca+SX!U&@(*{Wico;P`>j0_U|n>cMY5xlI*ttifZ;yA!4$lTe%y;;ZzL6B>?{yBIrFfaD1ENY7C"
    b"wYvA}jd6GjjNIW=dqt74FkTrvzN!eDd}DY0@A=biO+3TXUYb6C&$}ll-*Xltwc{ZKJGFMOpV1z+bcI;s6@P4uEdU+Tcn$$uu?TXx"
    b"qT(4a9D5^}Py;6HL@DG6VXHi8>cD@C!Ehi_`C%p~bs}GeW$zMbdBD)~@WsYzi(Ul*b1IX(uxObXzBr}#ta^{D_k>cKBh0HfHV72)"
    b"*D*$<?n_a9df(LJ&iL?XZ`R$L^&a6@%)-6A-Ft{1RKpM0M~E_;v^)-9%Y>M^>oyG>)=WSvak9t?8$4}IGL^71V7b)V+DV(vt4%$>"
    b"y*#2=XrpE-Ck+e=7AV#{EtekfLK>wL3g=l9hX&fnLJGI1wNFKR;bTrak@D)}XczYlsM@rHOUtFg)QF5U>PrIKRtPWD8VMI=+a(e!"
    b"tH$W~N+oWNvb{S(W1v=>OEsIjMsI7TtVeF=qI=Rud3Cdi%Z2R$#dEn%)J$3zggfw_xwtk7LSVpg|F<c7^R%SKeAelId1n6L{k(37"
    b"k30MA1Z#=T<W`$Zr0Q>EQMy5hJb_ft@B()=`g(iiK?ER4t8vM{#GEEa()Jg;C6cwS7>1Sb&k@>7kfjD)DtjuX-4b26Y5SDXodo+H"
    b"=Q#$SbD~wod4_DxIV+3S-vFs#>)T*_VP=aAf$zK|NTi(@RXC;d0q2RHa31dLj75@gQEds>HoMUqw<+X+Zio@gWm*i_tz1=v(J(Ii"
    b"AFy_NY1?H+)Nm@t<e1F0nn*j?ZN(8@jHhCey1`Kd8Fs9tK#K7>JF09TFty;ylz)*iTV0QKdj&1WI}O9ncR2lDP)h>@6aWAK2mk;8"
    b"ApqvPjVEsg005K~001KZ004Alb98erZ*y~FF)}hQbY*jNUt@1=aA9&~Ut(`za%3)Wd9_$ebK5o$zUx<DaH0~L6%|X9$&62KdhVoY"
    b"FSZ5)5s-wKuK=JWO~(Jdy8vIJ9+s0<wjKnqi*I*7?k-3v{cE4wjkGEuE48zgmWHefO<;^9yu<;L6j{kNw}lRgk?yA?D_vw{S#T|g"
    b"d{#o{iHs<vqmjzWLR*rU=jP{zn@y^g&E+>!<Rd3ua*GqBp7;|k{e+cSxl*ZYX1+@N=6e6T(lP-c`$k!nD{G~(BQNNoO6GwzQ2b!n"
    b"&YFF;EK-)Lyf<i{%X&n}q!5zv#Hwe>wuKg>(MZS@DXY{-ri-l!j9TYB4M{1rDnv-OO4to5t8yC>FFO7-BJe_Ys$9q&d=ky`wG7;{"
    b"dKzEGa=>|4FMC&OZKwB2rh)`+6@;MPy58jED)PQT)U1xlO)KH8*=l7atAiY1EJA{|)ws6GZd`<-qLg_+w=^WV+@g!_C>;}S0JfGq"
    b">&$Q(HP`{ckNid8*Ng{i>e*r&1k|cbveJNh>cQf#R6fg;j?c<L1R%6h1P(Epl%(7ka_`N#cR^Law68!86Erl5@baFUCN}5?BkkX1"
    b"U}U=LMMN}218a`i7j(E#F5*Jmr;_JY8MJ~?;ztHcbx~lXk?Xy+InU%^p{MX&PwF>9-CzXnrR`$iZ&u{6@ZnvLpA_l5L8r!($s{Bn"
    b";T^~DF&T%gX!kl2eMZsg#L31p{G6feqQj^%47A_;{a|y<5osz@kHCq~;XOSM-~^0T$pMymi{-6qglw>Um^EPHzD2Fqo#c7zY$nWG"
    b"Ej#aQRQ6^IFRMFk=}&0W>!o3d+2_f%M0yP#P)l&jlk~}HbcWuZ3PdI?$CVI<AJi0;P9*(A=mx^Gg>;QMqD+=dL-8@H$Z;-?KH_i&"
    b"$r~^Eb4)Klq&)dvfvg2-rUXiurWW4RweSXV_f1#+ZcMU~8NaAi<&g2JOy(9fV$NxlA-0v$8Nz2tSuwNW)7jiXrI7UJx0m!nmQ?wg"
    b"*&>xtLlVfCWd@?)Ix59lvI@qu<tn#(Or|(<L0jWSwuO>YY`w&T4=ubF=v}pgn?}nL9AdqP<IC=J<<cc?)FxD7BP_~Ka&LmmR2eX>"
    b"OI}?r>fLqiJu^lYzVuU4m2$-DNK-;R032U+C5NnVUreaAvK;z=B6(^Sp267#?l@?`8_SpJd0(E>sqB0ne*hP+m4Twh5Mm0lKTi7o"
    b"<*XiCfEC6GLJhR6cat&SNq9_nyZIGGWy{L4a=2pl@^V;k+xFm~3L)W)t3udc^osl8vZR2?2-`h6_Jx~Sxw8R|M54+{Y@?cxVGTzW"
    b"SdlaSRJU+WVMtuSJ<#!|O9-7%c$CWDlN4MW93{%ch5kT4q{}8FjmM``(gUscY{;+xzST``<cE4_BIthvTkath1mkhEkvrfWq=leo"
    b"Fs2C)h9zz1!jQm>=YnO*WZWj3VUyxfb<Ua%+Y)0SCm^qby36eX)OS*NXy5pu$u@3Rx)}PQ+i~7a!O5XYt*@HbZ*>arAHZfAczv%x"
    b"@dBT}S3GS6K(|(jp^JxJkb5+Tak$Scrwa`7AP8E1gO-eKbpd;J*?J?BCsSoE8f}$eg@z20zcnfyjZReq<Pu%_)Y35>d-0yZU$`>T"
    b"e35Ip3;yA0B|mG8r!#7xkF3uxf;8%B4;;RJAwXAP=L77o-#T>iv*tE&`Clxon+}JtjX8Zg$fnjd=jmSqdq~&1-NSfmM@|8GPUXm8"
    b"IJUYGUrQY0%}J{E@1f(PZ!p<G8FQ8Pjbc+LHl6kOf3?rNCV~$ZilM(wZMKA3>;ESGjI@#(A508SQSHRxNva#}6)U<6_aSsAp_qgs"
    b"4#o5_pM-G;W`(nO3g2^lKSGJ?PGt3SlfkZt)C|sUe&x}AhkM~Z@nrhpXrm!v{bP;Si&L}h`O4I}<S?oCADslPzrx0lYqGm%Oq;ER"
    b"S~)GAu?Ca!@s#5*%mJT*7^!%4A3)0kL4rih^ZYE`|0_c1a2+l&HpqfWIC;$Du)es42mtmP8g#qd-Xi19?Q-Dqs4C%02I!DOBHX=|"
    b"1g{+L8kct`lGH5kZZB}BdBXNf#A(O@m99*s!B*Blmgr#AW&KqJ8Q(F9>Bd<B*irBy271B&^twia=O<LmB0Rj~N4&rXQ))#R!v{Q!"
    b"kvpg*40;)rGe$iz+ecG43b)?BP)h>@6aWAK2mk;8Apqn+dVNR-003te001Na004Alb98erZ*y~FF)}hQbY*jNUvqSCV{2b#X>x6M"
    b"VRB_IaCxm*TW{mK5q|ftAowH!UL8xhoSX$*G#95$+mkHpZ2J(nge=iE8%fk5sW|Sh?+hu~vJzhwT?6Z^#F^pD@SAUjrj(BPLUFBy"
    b"EJ(bFMWGEbOHRy65;>oXM8p|+noMrVZ5D%ALc$=5zQk2Z;E@|0P)d6}k(W{#B6V-BWKPQ1EHg19_3Ll&*odgADA&z{HmXXD(=qFk"
    b">qcV&e>46V=UkU@!W;Rj5XNwAn&<z*CcWOx=<)WiWavx>@Xc_44~%=bv&Yz6WSlWSfJkNb#yvkMW5o-jU!p1bg-|19rhh58lv*cD"
    b"37x#L884D$P_9?h_j}iq$>@0kdq^Gd;!P-71Pg9F`Z#*R?65G3m=$7o4`b^0ZXO;%np%5J#)6qBXzy<iw;xyjBNE7BFTos>XOVMt"
    b"Q|V`jRC`U#0Y2Wwn)_dS1U@OB6MWC&w>XmpGpNN@Ql%^|Qnrk<xqC<wIA2fmY+h^PXI5$O!e;J;K7lU~0BlL8-i*>dIg9+ZXs}Yk"
    b"aBuJ)4F-d&J~{7`!Ta6l`Yw#l&i6}R_eq43_k+RReyQL3Bt)r;%dHH08z8`x8U0bknTJY>$7#z4-zl{nIHraUq1t|D&g<X?ov@Nj"
    b"Ca-K!LBhRouX<SL=46jhA*urjFScqcVU}&(aV#{~UVUC;1n7NSWrj{$XWBTlH6Q(o=6||Xn|*-mpEualucG{3WC%1@Dt$sH+>lSp"
    b"gBWQ!X2UO77z98|unuZoff{nvFfow%d!h0bl<e`60Nw9p7wtA?++=9EsP@r^(uX?Tl|m0bNI}i^Halbz5`nUP%X6)56gQPBnyNxM"
    b"CS7T<q^zK}P`*!GrRpTk_z(+ix12=^#3W#m&Ev#KwPth3!_pQtoIwU(5F<mTM)CyW?ncYsjRMteeS>Vt6VrBvi9B9#I^8I_O&~{o"
    b"B8s_WE?c!JuSuXq0h_JCQ_uH1%8<HR*(GsD8D8yC{!k(<S2l(Zh&S%O(6}s_UdGYIC7o_P*?oVqA?qjF`StwlvQ^QLJc!LIZ;*hg"
    b"Ibax6Y+I_}U^5TM4(ezS4K9Gk27TXuq1wczvYXMH@#y;R-<}>GpXm{c+VD~zCYwggvlQdD{B6)hTrN{F7d&;CV8{{-dWuL{q7u!L"
    b"xG1Dy{GBHi5M2jsRtFM->57$#*T=A86<)rCQ}XX23AesmG(%qoniYkS9{tk;G$JbvBnEv1n|%NtokgCraS=ver)?k|G;x7V<AaT_"
    b"(dG0I7C)&Vgb38K)%S79zz8MG+8*CGAPstqabf1-?~Un(+D1xAWo?wzECT|-(ylp@XBnp*PCj1SwTqq8u8P+}t_qgtLRwO>{cCf~"
    b"77S|!{JhIQ-E%))25!Va2*Uq<BqQxc1nEE+eUU}B?q;Cfd^hFP>Ayd|osE{<PR56}iw0qM+l&hMIlH_1e>TNIkc_W?|7_2?@xmtI"
    b"IegjPyBDu*g?38j+$784v#PkGf)Jg)yzhczCMA9W0VJ|8a2?=ETaXm-n^?q#yB3u5q5_FLhoujrB{n%c`3)rco6hRDS|twfDE6|&"
    b"kZq^PlwQcdJ^bgBxm4C9@VPVH>RGS^-4K$9i?zw!1hx`{!Fx{ph0g1$V<Cg0!LWJSZVnyY`#95|Du*X1Kj=qUY_(@NN^;xGwJZ+k"
    b"xf5;F+?Y?NFjyq1{R5|Cdxl5d4Q;*(?Cp#YU_A;DJ^vC7qDw;ZSpA{tA)2dm_c8#x*t9v?ZC-}kmnWJ~d?BFkDBU&FTKJKUS~t)Z"
    b"EOs#P%GZ4YSwR$d9?dcQf5IFk@r5i+Kz+>89nc;wP1Z%yyxz(E&c}nRF^+Snaa};}7eu4tKfc{Nb0e7GO5QQ(ABJDehCzvUZa_c|"
    b"(DA^1e-{Le7|emM-tJP3_u(cdSDl3XB=GH2i>-I)2I7sMs<IERfDaf+VgLlPqz8-sVS`OBma%sCFKBhCcY4AO<*B1)*FL?}?7Q|q"
    b"k0#ITFW(;!5jz*2X2Ig~`IWdS!S?ieJlJsVq7tl>E4UK4$sXX~I2RHQg;fWg3SDOPbkzbGOsd;C{|0}u0B5GH6d1MMg(PSMRha^p"
    b"dxsN`g3MlG8oskXscfpVa|9@E<YJL=7tIOQaaM7tI>Ldqa8M@OIri!(<{PbD<~UXZHf)z5+voPjvGom5%;F%i&@gcAp*~<-2|IVw"
    b"9d4#4SVIJOonOGbl}N$-5Z3$1cY2)<f#`hPU<QG_(vMLbD2l_$y80=ZvdfAWDIog|+4z7Dh1VhMzE!uplR?L@RX5nr6lmaSa!2mI"
    b"llzD9@Bg|Uk7^Tk=K!X*+#V0U(uv}{fPuHfa)boBBm3yRt4CLVkegGG@B=8_Rr+|F>xjD%<WSk1UV&R%R*<Kyek!2XWuI_H3RzHc"
    b"jWpR4bHZRG%sFFZI3$#@9A-tvs8ic8D82=S{{c`-0|XQR000O8001EXWd>w7$^-xaLJj}`IRF3vbY*jNb1!yjWMyw(X>N37XL4b5"
    b"Wn^D+bZjqSY;<#ZZewy`ZC`9@Ze?P1W?y1uXkm6~Z*nekcBNPSZ{ju>{+++Vu;~gKw1oCfTia;kD6Oh-6ak%9ovO$o4z+5W)NzV9"
    b"^^f0c=lcT=X;G^<_T$Izw_ncA&|-G;Z*M|Zga@Q|?+`AjONqEdce6?F{IuWmM2}%fMC0rXEys&x?_oN5>LQ!G;CJc?%-9aCJRV4a"
    b"DJKpZ?N-d=!1WKpOa?o?5_p3)o<rEF=6In2g1_m*65Vr2*hzri33oh!0=fy|Eb4K@s4cMAbrI%{LUT_dhrENFfLimO=enA05&FI-"
    b"WPs!gtVnP53R^ircIdi9=-q0?I2{a7@PZw0+uPvaRWJCM5h)46Lf~DX>E;AGXInvGcI7cf1CS-?s+HMff<Q$c0Bsj-h{S=!Hf2=q"
    b"G}-O!Zis{zO3K&3NVLRnA!f>)jwXK$NUE_X=$dlOl#PhM*2b;T9=Tu?SHs?c$kB_ZjRqJqWF&9iU)l`>kB{MlNTs;r2oeMqUNK?W"
    b"W^4K|9k;rBK!U6lW;A&i{cTiG;Lg>nML4z@u_*ULX<<b;|2CW)1GbL?gXs>VDVUBs#Id3{uw1;MYzJaT0f!*qswy&nW67OQ%vNTt"
    b"3W$fBttT9?mU+?t<4ZT2u%n3*-t)m_$`_UjYqNFpIGk9shxxL?3`&95@L@M3pu=tu4rG}W9xLGb6`b#FiLgT73OVIeQV5(M#4%g9"
    b"!^xt0_Le#l(gHL$2Ho__R$p~Uzzr^99H3xai?Vl;fLj%7ql2Q@)WHDjkQ(39Q+vi`|2YfR?p~x_MA{Xkj-`G#dK>l2geL&PjdV0f"
    b"N9TLaPvneTxesLLKvns+f^gUyy{pSAKtMS4stO-#4F!iW#ZmaKa;4Vqro$>oIFUU19WO^ISf}}0qIL{{5G<+vR!cHaOJubIQDqo3"
    b"I#(K!+a2@kZ2R87%rdcOJeR@6FtBWu2v@OQlB`vUh(5uanCX~All$rT>*FmlllVoZi3S(w)2A%-)s!(%Q`zxqPNhD~YRcNDkhp3`"
    b"lDmqlu54;dT;2{c*Ok%I=KAWH2UU!*7+J&leE5`DBT@eMs_ui&hgILN-q)wuaIx5D0=tAc_Jo3dM{RGna~?MgCC^@eb<oGh0V<TI"
    b"Iv><iJx=H2yZgm*JRjfuL^M<`<^@?GN#dZ^)f+l3=oC^m>Y{eDorLwrN9t6iLsEWGGmH0<W@#p+7##($H@o!IQZ5`y48_~8nZN$Z"
    b"&_aXJOs}?_q)Dl2nnrnZ{YBPHZn93vFzWf$1)s3C(QQ5QAnFXEBOOkbi>K*mKK!N{RhO>ANd8t_j?@F4MLLGAt4+=R6}`@ka79h}"
    b"o6(626@4~O`q}2J9GSUUsE8>_(dz*YRQsyxsaiv-u>>Izw2shuszx{DVE{5yp6h700{dWeXi;+%X;n4PPn?KqJR0Tpr!A&xh@l@o"
    b"eUC+8TWELDUv1w5<T|-J%l1@(rf((Xt>O)&{ip9SHEO0#>>S|?-CXwq>X4FOR5s*2qRwxp6${QuuJDd7-ugN%9vJy1Z6=<t&FI1|"
    b"yP#HoW1s#;MSuGkJ(WNIkD7*7GrFDYLOqMQYcuVNt_lzcz-u!y%FoKxpIK*xE_2+^)eKQ@_>X>rH2wonO9KQH000080000X04ejB"
    b"{67i+0HhZH04e|g0CZ(@baO9uX=G(@UukZ1WoL3>bY)~;a&&Aja&>NBb98TGYcVo1E^v9BSZ#BoI1>KuU!mi!YVeLj0KY-D_>f6F"
    b"GpWr?=HkrUUBy|Ikc7<y0}CRFFO~m(EeSAAoZRjC0|udPb+?}GeuQBdmsN_yilaDXJm+vp#Q{w+dW-I2#xo>%DG*tbIE8;Xkv|YB"
    b"(8YXyg6<s4b<yS3xn&qeuNSZLtbobIGABjJo97iNS4kW;k6GD^ifoN?BIGcthrhvNGo@%{L6SeT4^@~K8Rcc!j0nEYqd4Kc-sjon"
    b"3<XMyiLo5RxNjA_%#u59_ARgoJnKob@yW%PFK1UU+u)vUN47s^oKO7mhzz}GGIm2dWVQz*&X|+Xv29}X=2sUdzu^z(7a!&z_}D}6"
    b"GsIm!wQU!JKdFG&S$D<}GHiF^P(F=(H=GbQbUAk?Q#+bOA$3O+&xs;FacpN~478S#l9XoY9WMkgw2JAFPsYx8;<0eZ-6;h#>D1$("
    b"a>62?^N>Y^Oor1&h1#kmPqnl^vL_RV4_%js&e(}UHlZ%H$=J6;LMfea;@Ym`G}1|&^011q$nx3)>PC_0xMOEH9gSFIkH;<zU2o`c"
    b">ig4C7=}LMQ~peW79RVa%^9O4q}25zn~&(o16ybWN|-&g3603e^IPG3jn`EoaG7WY4js~QG-S-R{VAQe5p`^j^2x{xN3JvFVdxEg"
    b"XXw39;6047uXS(|dH#frndh@;VuQgRVfKjFz8x{R`fNJ3snZ59Ap%RJ^8&{yO)ADqtq8(40vtFapV*=65Z5CPnM{e#hqepR4Ly%f"
    b"LlT0br{1^E$Mc!Qhv^K^*d8Fj4qSYHfLwVuR2Sdx_j*0XBLrI>M=@u(5Q$mkr6@RA_m7lGFa(O4L3D@=7%|kVC@WA()_efDm~$#P"
    b"gX~2egjz8qMrqcX<c|?Sq+L?$p%RwKK^P7<;I`RsCx%HD;+VnQI&H0TMI19S<O}qe@YIyL`cDhnusGnBL3W|{YJtAB;twodLL569"
    b"<ET~om!P$HYnpPF#3e^RNK)}xQDg<I_b82gI@-F}sW_ivfwVo%+ou6qW&%CdD?J%{{ep|CNM$VRh!aL~f$s~F=e%eFB>01n!BI5?"
    b"0-f?KD@!VO1*^=$0PtI@yff;cNdZ$iAE(Q}s6=$&)hp5!Ng)7jjZo-1JVf8lzJ8sZwoW)MGDof-+R?NxVfJzcxM|kqsb8a1>9SVk"
    b"CZ+g3W>D!m_x%B~)Du+a7)oB}9#+_i_Wz}0ut<$vEzOOURBIxEfF%gbq5F>6Qd2uj7=u`MM+#^&=B`^0c~;`gEFa{=P5rQu4^YIV"
    b"9gqlF2w)q$@aBIPecgu#Ohtjq)tZ#I%GS;E0e!1|bhM9eghVtkbl!zJ8Un9nvS`WL^`|zUp#`k6VgQKE6GHhKnw3oI8cr`08nQ~F"
    b"(4twD3R6q>Wr8{XHM5S_VZ5xes;q$+L+@G^M8sKIn{k95^-YsUoh(tS)>fK(tlmjHIl0cfG%MC5iT};9ta?yyvjV4FV8&@e^y;Nq"
    b"W>rCX?dD(6k7gzsTlUZetv?~#OH`#fp|?;I?&E@^js`@^GG3<Aj?zNs**!06Rg$@g`wYR7vZMeoO1UBu87g@$#br7Dql)iHB4ZB?"
    b"S;VP|lGa&TN>g{S02RjXrm|siJv_1(H^`iy<LmR28$7?d>@Tht?7bZB%j)uO@p%3FBE5OPc<TT9H>0gQ1Els)YU37A94N5cH6XOc"
    b"!ufTPY9r9Xg?WqNuf_oBSPf8=kYyQw?3eH7S7+yEUuSv?03lj2fWqB^;sqd#SyN#Zvr9HAPNk3(P*M}w++{dQL4X>Pq9B`Y6iVZ@"
    b"9fu%G)}_j5oaU7%W%~h-vP{%l4DOa97L`)8TQgs>BGXWz4x<<d7c>VM1f$@~?nu8=Quea5TFJG0WZ$6k6Ffiu^6h*!Z*{$V(SM$*"
    b"y7ih_!Uh1R`@YQ69Y<bftKO@<4fu^-qLKUeiWEY^kW!ul_(>`$a}rZ%f{G5asvrrvBSlQYgj?IJ=_n~Av;p)8gaGnklQppGqy+2f"
    b"%0gF=A|$ydn^HDcdJE$M_8Q6qz{2WQ9_>zDdms*fy726=TSig$d}D_@$RQL2djPSsTpQs(Q)gNYro?2sFZTs(px&6;)280Fdk(c?"
    b"@0QhBa19;D)Jhu{o`VGO1mXj5=r`-`_@jRf+@A5fRw;!273z9ZCt<;9Rsg}QQj=!uHA%sNBwG%Uh}S%;nnb*h#Y&D_8JqzjM~s&a"
    b"D#v9p2n^_ZeT5svO*=4G&pLjlI=Wduv$$PZ@<b*3Tp&uSa@C=XbriSfJ!{AQQZTSQ(8B7G7e&ySJ-<4=_<q&;7&N|GTCt=cO?W_W"
    b"!?9IhFpG;F2ELc0Zx5E*=oV@qp#3f(Lm@Xx;K+9|6d-HKg=zelU7npEUtL_va?=VK{kCGKfS7jtt)ks(LUmYB43JvqVpE5=_QhJ?"
    b"!qwEr-!ix=Ds^m#OM$c7;3EML>iKyAi4J;ecfml(^*f*g%p1BZXm%>8HdG@4Gdrhh*^gi|)k6I(w3>sub;ae$ofMl>C`S~W+?dcO"
    b"qWB?bX!n6y#BtpN4YCN5j(1}rv#LJn>vvn=)Wlx)Qk~FmaQWv#-L!vpOn5EZYn0U84OV@#<+UQsjs@uYmv*xux(5f88tR`vaD5Y2"
    b"al+K?PkD9K?LX4&AOaeibO?0k2Vx1Z#)>SJ5(f?u2d*v8y2yCnK7pI>?_O0Pvitz(YLzGz`-7-#`Sg80!;*A-`2I0)^w50v?fCNe"
    b"YKBkF0X_4;d3BjDfK5qdpjtK?mW4kJ3AKYW1ImSZ12ys$1t%ZRk3Y@Ts;9ubKL6{(<=H7vFZ|{BpMmS4gVV3G3x!SvWB}EEQ{*!B"
    b"Zo}HYY`5>#+48Jde^ioI>!^U-Vf!^gvi(FI8sAhRrAZ>>IRz*TZob8Yd`0f!tk4Q}X3JvV&SMox)aN>j=DE?o>D15?tWd0SZwHXY"
    b"L26S7vtR(C=#K22-m7)&Hd<XLB4f+Vl?D_MNN<MBM=b;#7l<`SkK3i*wM)HwGG5k+t>OC2uGDlo1(75uKvJL`g*>5^Q1oG&@_?Yj"
    b"AFn{Rm6V+|Uy)L^R{h;(*H17LbZ)JW3^g4;s=p(9$evWxp4t8~=!y$$4Ta5&0QpMGL6yc(l(otyo$)Lt%QOR?K#iNaRr~gCgxXlt"
    b"H?o#AD+kElyIpFDpkqAR_QIgqGqqd$_NLwwTaiD#sG=_}v{4wsSh5j}6;H!>P2v>enxLsq!LlMZpM|aCVp+)(+BfwEPCF$n;#`uV"
    b"0ArR>jQbr)i!g>sEn*r?2L>a>Cg*`{0|T_;Ngfy{D^72r&!a3tYf}7CdgDV00^P8TH?-E<yie&@eveqws}yV?i*mra3cH37h&RU|"
    b"(5V`MUPb-Mb(&9Xx{=Q}K-bo@2Ve*iA@aSoWg+UZp(6d>e*jQR0|XQR000O8001EXXI%V<*Z}|lhywrsApigXbY*jNb1!yjWMyw("
    b"a&&AjY;bK~ZFOvPUu|z>Wo#~Uc72jzYuhjohQIq)y!G}W+3Y4JTS?P-jIARCk}i-22BQ?&z9gcuBqSLV=#QTqyCloH8HBkz-FvSd"
    b"ZZN=VdHXY-^PHrmcvg^fe8b61FkQ~$(d95!CKk+*2?hh)lXbC@Vh>womK-We1+qQdj^JtqZB$X^jw^{DtJOD@m2g}OFNoSOt;yKS"
    b"MrbA-39P5_Fd1HrFu>J#^x=9K!Ldvb#uG?pjH<nQCuw2GF)p!Kef1ipPx^~OmygX1yy*qd%&?NY)kC`Gh1;=o937)9{df}T^g23k"
    b"(p;0^lG5a_k|Ax#dOoaqUK+0NR<r5d_uH_QbbC!{IA1Ov7wh?bm)vpb(l8AAJuY?SkPDSRMQDRxN0)Ij89tz3jxj&?yqq1&*-JCa"
    b"g^9f06Uhkn5ZJ2p&8l)u-O%<#LAMItzh~9I2~cxGrv~1i59_ESZC&AAJN~9|#~o(^8Ev@?0KP%*6df*7BzS&)1zJ-&a`Sh5d-ENA"
    b";xk?~)yLb7pD%hz6jst!S}WuHa(LeGt3V=bUPZD9z(mdV7GHW=`Q_YF3%&n`--cde(RTlf1IR<BD*rbtSJD|J>|tET6Q9x-T>m19"
    b"cyjW{ht8@$?HUKa0Z>Z=1QY-O00;m803iSnk3XS*N&x`K3<Llj0001VZ*OdKFK%UTZ*y~FUvg=4V|HI+Wo~0=E^v8w+`a2|8cDJ+"
    b"`rl7cdwSV`#2qAI*?4UPSi;r?gJid@@zg4yfU<$2sX{{T=~?F?&O?0rHNO2O=SfanGOMy~fV*d(^{qp<ZK%piWMpJyWMo`^(Q*el"
    b"ZD^0I#pG05yW?C9pFI0TyEg5ce!r<X@MdP_#@5W#9;}tSHfEY@I<7V_7sIKRKC|5Mda=<;`I=VHsLI${%^!^wlrQBsn@k>Cv;C*z"
    b"nc+;K)x6eSnGcrvs2PiqHa8b*N5l6QH~m}f>ZaAc>}R!w?P@C%`t+*XYj?SJvC&?q-^_i~md47ppu}X2U^TmU)L#4Yt>&zkOMB(M"
    b"f&tE#Gt)J-x83tbq0wp<E?QR|&77}ihHKdi?fT|cTdwQ}Yh;e{%IN3z!X8`0sb#LTrM+HhpRC2mesr{Se);s6(f*(R>;Kkf#=u?~"
    b"u5AHu-Mh=KwXijFv;6P>T3IkC*O-~uVte!7|214wXH$FSXftcFFtt;y`{YjHSw%b4ZogX#7dl!mtl!oq*3D{;v2ZkN;XpG0s<~ca"
    b"TTOFlX^RvNx7+ALc~krE|MJE{gZ=OS1*09UeYDYVO8HV*TUbzoXTg{NY=8UP-{f%VuLml{$SueL9l(f8IiLfAXtf?ve{%e*r~I>L"
    b"=PP@?03<>Q%^m~laAvqg=gG<c27hUWt5wS{2gUJ8xmY@>jbGNxm&bz>V{lv<k568{tW?d>aj|@SR5?C<wp`Da0DxWu>iS}??A*$7"
    b"hEMpT-Mi6yA1mc{9Y8VFCs*_&|EzD1T^jt%T6{NGr<%RU!CWr2UgJtDZc0V?<n!>QQF;3|4@Bx}hBmN`)d<L*@M*6IKhLZ=5|YM)"
    b")(l6}R}cI{zM29$XVyTx6ThB~SN0qxWHvJiS1^@adSt>3i?a0n*|Xk99l+Ah8vV9bm(a<l{mvJD+Nkow{>@#l+18skS67`|c$3-}"
    b"qp4?zA^ob+e@_jL#pl`CO{3S+yS<yYolER1g~Xtrb#C9@UH__gn`e4Suce;7{S+w!k4k!}tT*mjDFV3NZ{O-4+s)gX9u!gsb_hMz"
    b"iqD=s8<}J6n>Eyjt6}LlJu+M)bNWn!4`91zjuBr#M9pUB_BIQ&WVspw`AQ=`G@P2l@6LLztsT?RHa5^4zt7`bVJogNn3?tauk>SV"
    b"ue1jw$d$2}nCbG-vFHmw!}^2w9SiDy!J1Nxi>8Nf-jp)`fH72yHO(4p!xtsZoH+mzyzmNB?|EanG#8`vFhkE_pmoN!50fziB7p92"
    b"_zFZT>}Ulo)-wN~rtb0QKd5--MfvE6hqW@@^=g5|1wLU>E&*@4?KndnkQ+g(G0NGC*^~CJ1AKiwa7<UT;qTQ0pc)o(yIXCxOGkxv"
    b"x7jZp1Mf8-fEyXaQfIa?GGQ@LW4D(dVbwn&){)hE(=l8@*E#wLEk0WA6bOA_xhY3$%z(2QTL0!P@@og1qL!v6lKK#suQ|3hn&m(Z"
    b"SU6DDH38DO;X-pGTq*X_z%?^?g58Jr1!VXRyc}ERY~<wSIO$)Q8!Tcu#5)&5laP_6+8GUyk8gn~y{>CBbHSLxAGL#0v0SCU{25sp"
    b"7EEyu7|+97V?A@zDZ-%j17{DW#TunDvR7>B{<QX0`;WRdz;b^t%KuWkTbwKmm{hX>h<A{;t`}ktGi4V;;ID2SHi|s*7M%t};NRCy"
    b"OXaWG)XZ|-ndt*W1I3|HP5g4ab7(7bXaf`E8o?p*D@U#^*O)l<-~XWR!0&;i>ZP(r;mTs7wv+`0ka79LW9^MU2f-B=4;}E`#n3?h"
    b"fP^?Tkun8z0;DX?P2J<s`SoIH48QA$v2^P7MJJUdYG45Tnm{Qlw=Tg_L8ZA?z|2umq$B7J2Z?yt2X=&bfLo-4l}GF4%)+5yePsv&"
    b"$&!VPtf8BR5_KG!z%l{A<HWx*f$=-{@YmOR+Ark4R_h<)D@iE)0_oOY5dfor<vv&XdY?itiL`5xSJ)K4EAJvN7aqfwJmJNREzK<l"
    b"1x;AW3y>F@y{140N*%Zp)PsA){b{cJ75T8oPc3AB(KV4PpDIfNfs-xng3)7Y02*;20TD7<*WA#21j!jGfq2gT)F6jFH(dkaO@(NY"
    b"=hvH1?<H*obs8a+JN0Mts|pf=LuK<oMh-IM^dJR{Xs=}^fudG`d(UBRd_F{!wt5OR#9I<~xq`)KEk%d<5zxxWOs5QIXjw`d=4NOv"
    b"UF~jR;rkYqYOhv66TtJ~<vx%uK(1@_o1Kn=NR31<Xn?sUNPSrndFwQJ<xH0Tg}rCsaY_;mfkaYbBTOM>QYG;ew?%qLTUP8`ClI``"
    b"nwV~Z+k$fjNik909-edT=BtE`SP;NbDjya%WfTsJ#6rSE0Gj~qJ-7&HJxt9_I#rB*O7LHR6yjlLpv8_LcKs;m#%Q#H-MB7cV5sMC"
    b"z+f^J?@z_Q-Vns_7Gt|kTn=^(SZ#IcnGS0pD!>sU$50GyIDS|QbM=Z&Y$%w(IWLtB(1=E;s(VZ<3+Eh=`Rcw{p64h0IuH06Sra%+"
    b"r8D7%V5%l7V?H-mOg5!Vb_7S(p;`9{N*7P)M^<i+;@@zCc)**iEcdCNf|FZ6l_j25PdzVIH>u~6H-&3KA>EiwY^XS$*HgeAbEV@#"
    b"=j<xiZ(ZVU9gvrOaak3OBS>Q4krH*WC5X8Z!}5?wvlu~*D3pX+uCxue!{u71QaWIEWe}HtYk(}Bm1kCcVB7xFP<3PNPT?>L2Tb=#"
    b"2XV;)DNq*uZ4Cm8@|$5@A`5d+tm4N~o*|Y+kYte#g)q(hN_R+F)fd(P<Zyim;;sc$Bcw?oFjUG}5L7ohYbNStUxf69@3wM$*0|9e"
    b"H;RW!)0k(qf#I+mer3TUC^mc`wTqJ<4u#;|d>YPdIPHJbJaRyh+0dp>OB?Xvzz>wWIv-()y4DQDbD)NiiBbe~4Fa_g&c)CtC}UC`"
    b"kVr@$144KKme@?FS@0#Uw4u3j38ToB4d4`yTJP-bpAfl=D1fr?^g1YKct76kDT6oVWQe(1!B7F@0=FKNS{c=j&lC=rLk-s}$6hhl"
    b"5|3cub%fbit&FEMSAU$+v6BkF7H#>UeK()#EN*a#LIGItn>SjzdXVNPFG`tA=0)kqKjYEk!@7TF#QldKLUVaIH0dNUr!#LN{o!W-"
    b"H1l24et~g%$}O5Vn6Q<}tXZDm8~~mtU(TZ1E20F(oH;DN@riiXt{cU@pqH67hx4Aly*~mMtQP|(?4|8kq&V`<2Gx)}0#E@Gv=>^s"
    b"^!l|d9x5Xn|7ShDAMW9J_ZlC2?M0f4P6`Yv58Mf5aO^AZ+CsQ2`$A=ajqqDUXO^}zW)Qru!{!C@q&d<hF>-%7L408b7x=8qIqZ8N"
    b"DteX0zd3GXYh`C>FU@-D;&b=r_M+YI^mSO$s5<Iiwr|@yEM(Y+lDKh3@I%~#1oHsOT#T)W&io_oF~uxu8yy$^fj!ft4McudPk+EK"
    b"J|e$<Lhb}x-VAv-P$!BMGh{K`?kjC%!{LCXtT9knuW?m?sWXAsE|;i3Ru~U;{F($Jzw_4>|2F~fx<n7K?4e)mKq>JCSA#d8t+G**"
    b"kg#5{(iQe($xp@cF35nQ3Mr}lNl;4R>n(~YMHgj&DED)^C<e6djq{#Ra=HyMKH&7whb20{Gyv9inMYOc(O_l|zt_3zd#ZKdcXi6`"
    b"9F{W5!>@tydkCY3PWRQ42?BvvC>0lXGPc01@>p?h<tY%A*SMo@wCAJLb9x_O06adiX5cjIEf!oqt95X-cq6R?xFAEo3ZJj%Iz4yl"
    b"rDK1=T-u~1Fi-+^OuR>UAh>cwW0LYn;|9C4J)_e#`~|xh78BybTN)1Qt#BKkn})Mqk+L3mch+BP_>9g^AX8{8-)ak}E0uOo8*fWs"
    b"dCFrloZ`n=+6idrP(YuXb9?n97cDNp-tDD^qTMd>!ADh4hNz$n;Uf=!Rf{i=S&yKi@O4=V7XFfcQ{Gd$fJt`%eK6&*3tH@)e#5Vo"
    b"g%bp0S2tc8nrqvdGlk9j|3t2V6un-O^gGNxWKIRer-MuI9}fW)^&F^V^b;cx9Tc;?j+4gX;~EF$K~+>$Xw-FR415q*S<{w=MPbo8"
    b"|B_u0gNqKzXQ`(OA0uWZfm{vMvBAm2t>5ST!nx8{g#~gMb1`wJPW`?Zc{PBeRUNP;ph8%r_$vk!BvPd#;I*eA4q31BAcIVD2}e7V"
    b"Wtiuo?&U{7cuz&Y)`LF}iOz7K@`1wmxLu~eQm{?G0v8I4h{0aoAS&)lU!zhY<A|EbrGu4nf&C^Me3?<P!+H%xwn!2bBylLy?Gr_~"
    b"m9Lq92s*tF75XYx3<*@M^T%;`swxs^_GdHKz*p9E9m^*HI7LpB{bLx|^>{Z)1!aXj#6JdB!6!=v(e06CV?H^Ir1l|PyRI~(2pM(y"
    b"J6YbPt%A;Z+}9TMk0`KBNfDS+9Th9}6tWId+~}U-MPJ&pr-ePYj9EQ}oHdnQ!C`!~2C*BpToL7q{}IA@x6!-pG%i6Zzkb^}zw0$_"
    b"J2%&QuYHdHkhtEx)34fBH@(kW8v99|N+xu1h}H3&qoc}@H5_weVT}Pbz9_;fS~e9JSc@{2t!A=tMz(?IgboQM1G+q_lyh*FrIVVF"
    b"30N`70?CzVT{ED{O5Bj6roulR2(8I06fT~SzhWDn@`r>XL0~hGW=y=r2e4dLs%QcYNY%_57bCpgM;LMv)RES?X#XmWMRo}#5+PX)"
    b"iFo@70i_=~!ugtPW^h#Y;2U5&bi<+5wck^${Y;(mz51t{UQ0*VD&<sGOVQ*y2D~M!hpT1`Ay6S>U_l{kwycy*tcZ8Fx)^QhRJo3i"
    b"sSjmLSAPJI>=l<)F7u%+SctSFy>`$t;SX=~fn$5t-woy1@^EUKJL%AM$<xxuW*&B(G*r%HP%@<p2Yk&NB?)$-;5`%~{WiVYDb1@h"
    b"z?u?ZaUiIiYAMvSh&|YRFlT`O05B;Ma2Gh|Iu%gmJ}fWP|LIi!^EDi+Z#zxIb+3JP*SWma@2)?#d!4tPc5Aza9U=64QWfj3G;a+D"
    b"l${bmQs?Qz6@-7Vwr0qy=cJH9l!eVkcERP?>lMJnO?U(hQv3oya&5(0D0tf(vsxG=5N~J0sbRt1B9@O7>AmSy%6#1gpI21Hptw@o"
    b"6C!4oJWvD**hUOYfl^=de6O{0TGd)R!D4RfpL2ZG=o>iP;AdBN$iwIyCl4xgI}Hbl8On6>K%w5);rY-3y2pOP_j7q?IkQ|Uk(P{V"
    b"-;26r_#_R{WnK7=P8<~Z>PpqVnsBtNYqVo|j0PdY<wp<(_zEJH-a;v?DP|KN<w>;Sdr;tzglJ>&l=klOQpHlaQaw68sl7A?L)aP{"
    b"XU$goZHl@a%Kq+4r(bv8pmxM0$e~M+=tk8Tqn%&-=I!>&RJw8tU*&lac!kBxd_<1;Ggqf!5X}V}f`%u?V|yr5Axs(VwRR+_R6YU*"
    b"!(ZW;q8;*kXFd1cztG@VxDUgo%^0?rLedpHepm{W;zm~cZY>a19t7F2Ie>UmI<3IF)WDkHau*LP0aXz<Ro6-prL>rl#M{-<cpSc3"
    b"-w*RaO7Lm^cBLHW&6xsRF#;URTL4>?$eIx&tvPsYWeSC=oHp^~unG)D*~<5UUP6sRo$RRaXpP({k)k<r=%N-56!zL7TT5bvp%F3w"
    b"QoSx_qIz2UdVhKfhhT-gVcqXbH)4iRc%U^MzNQxZLGT3y4?xjq)wdTD6Gj^_X>0_8Rx^r0tTYs%BLz%i^xz@-R1Y5UdpH*qx2(L0"
    b"bA_E^C-c(&MFT2^*AL!uqPPhH&}mSv5+a-`yZzx+$%`ZH_IfdbQ#L4zY`v?9d=!Bo8{CMqVf6fwiNNZg1_jQuz~z9`*29u*1g1Z4"
    b"G_d_{+Ox=Jo7rtw+?p1?$o3wr>M1-Fez<E~vXGh8_PFF`PUvBRZ@Y(3&ru1ehgZjQ-bn%%*mO~&il|8bQrH-nQ{%z1SFggCj?Q{W"
    b"Jb|uj_`JD#(ASl6T3+c1=oYX=c(%!YNi>QyN9jeDj&=1)S=55!buC@OTRnV{(Q-n8<TaNIyvC(ZSBi8Gh|jPF95_h#gerRl6K8A3"
    b"x0`KTvDvJ-G0^y1a8}j|zao`}gWEaK2e}5I!TAAjnFDPKXHBv{_Z$tpJ1daCZ-D7upSSz46w}_!r-flmR--Rv_>#ieSfvy?OMCD5"
    b"OAQKrbB&3<Hc)jODp-=OmGMi8=>!?{%ASP_mt@x^?s~WyMvIhXkt!Ck%0t~5MN3s>sbg6Ry({c!!I3OzV!@?l>!=fR&1gwemK@8H"
    b"vtgv?vK&I02A*<;z>4ez(4-s1VpSHdR;jQZ9Z5|Vsd0PDSr}`zqMR{9d=p6CSW8(n^UTws>!e50^|WKo#)`OrKl5<D4oJYt)|?5J"
    b"{JyXs7kic^>+R8=g@H-iI-WdD-n_^^0nSYuSkQH{YKbZTxUyV2ObA<G@2$!%>e~HR9}lQXpsO@Ogd)qum<oHg%S9>Ar&YHCcp;Z1"
    b"8l=nbhkm`F6M{PUU82R^0<W$BdK6>~7iRf+v9{6D&qw08meQVU=@9VhJp^$h2~tjl#K#3rP#6s%duTd12+5N-As<1b4ZM-`BarH~"
    b";~gb45mLK{ny2vR&@1y*oCjlQExzy|_4iUrJMepnqr82qdiWrk!W+k3wBg-&;Kq&?FXD2VI#-x%L|hg&NIMA!T8)v3#TEmdg(v#j"
    b"UYPzk4A}b|Cw357?I5esvZ-So*uYH?(ZsGDAbtteYo>nr^Nqh-;$wzbYNbk9t(?`uhBe72kpVj22~nO}QlxbNfz9{v;86}B>bX{?"
    b"Q?&oS8hXDQgu8`7&Tu1vEoG6>_3rc0_7w);{hN3}h)A|AD&=ZJfrF-#Z02A_qhzC~sp<j7j20|7`z(w2OD@s^Qp4gYJ)k2X5&u97"
    b"=)dkQSZJF=w%Ld|izZD0Zb=r*!w-PwIhv3eBYz$U|0(r|6M{HJHrF17XEI4ECUhwG`H%uNYOGZs7Ws)SjKULR9Yi}J+wnvnXthj+"
    b"MLgebORT&t9SBwz>_T!XdJw4di*}A~r@4u_AfF|?OB)dh%;Db|8%&xTG}*ula&n9Goe=ZU{w2fQ7XX#*$Y;W0qps}F#7mQ?*PBe#"
    b"Pl>v9RfySRj})U-h(wsX6K7E=NfL?Lz34S|<!srKk-_h1{1>gEu`mOTuN`x|p20~1J=geT;yCa`EL?HBG%&TX@m<)uE|iv#KP_>N"
    b"J;5GYUO0Tgl-C-w8Mz{mpg>KVd>SB&CA3&e60`!2KEj@y|H*3h(&T&DdJ0!%D#B;P5~OE)9<HUeeky{vEE~`7xMWp7?2AHxBtYhO"
    b"A`X63Xv<xz`Waj35Qqlzch?=XSiEXq-{P%`B4R}dgy;g;*mHF=p{)^3W$`}I#7!j`fV9N^UN~3yo-f^+QHjpq_v80^v6hKAgyaye"
    b"%N6Nwr89yfp*Oxm`>9S?DiKyH0U1??S}=j!6Z;OVn6(B)7UgCmP%5jX#lPN3Boo@D0&;G!i!CZaQdlnymwd2=lXcfXb2vxSdmr&@"
    b"p!^cgHvBxP6ETz}-Ws^+4E&=DH^9;{uwpz3iGTJ{nqoWxzMhdfQfTGMI@25jX7edxIIW;!nMYz0J6Moy;?0e6sWG67W4_pkeOKP?"
    b"`t?>u3}6-7O3M#W9k>`8O9!<Wz|+t%=M}9d5rP4oZ~}nQ3GFEAUK_@o2kHIkiEx?y`{rZ}?frdIEXhAR_n)@BMCW}y2fWlW76?{F"
    b"MlxXI19B<4X#ZM(F&V2T1!#67<r8nL*J$b3xwz=y=Yl>daYFNn61C1~F#)?f%Jag9S7;ow+Hz`-$E2s5;6a%?yf1;gBfggXuND7m"
    b")&F|re?9T9ES9KiWMk{)bg`cMZNK!(mx_Tq4uX|@HTiO#K&IbSGMbkD$LMc{zeOwT)_hd{iTPOIM%upB+rPG(3c0|%q(!%N=rfa2"
    b"ckJHBHpTBiR3XPLZfdVI$DX4LhU3CQpIY$G${J!U5~&_`v=IoVu14B;H?K6;_HE2pCYoMotUFN+0-!G&wu;7C=M_+_@n8}V1b{Jm"
    b"upEkRp&*cF@dbc(ymLWe%dq?BmNtmL*hR2svf7mvSb!`g$^{vE1Xq?f+c*=IvggW<tBa=}msy$obBW^cuCDC=dK2`z@tZpk)ztzy"
    b"uC(tV66Z{~%*pjcQg3hsv>X6+r6g4j7kK>_bT$YGw}S0YjoFy*s>C@H_!);JQABao_12ug28BYq&W)hnDyv*T;|I@PiVF+jE(F(-"
    b"83L{P2Lo0o{2B8?os0EKWRzvVw(y=>M{pa#MGhASm2z~al8d@@$`^2pwHYo$9rNiCZTZE9#!ulv428%tzVCa4B6d?n_g25WX|zbV"
    b"bW%~s4Nq}VL|pB4iP|@p1|GSz%d1A=<5dF|_it+p1R2)tte1d<<rD8y;&>A6nK7?)UdoW#Af4tnaH`}ld{;oWz9=ozGe9*WO#J+*"
    b"n_r0#s)+(=!eLkF9guwHK|g-{{Nl9(=l|8rSR%KanG<7niU#*MCS^_L#F~VqAmeYSb0Aq-i4Xw8RF>j{aY%F!9b#aa1n#SO7!xmw"
    b"fj<bQ<$I(fBxY*)>!G-vA|q&el<}4e!<LDN7}&hzB0eDda|daU0(e3pFgGwLa*1+Y7x-0XXJJ0-dui#h;GRl)EV{3bp6$)Enx3Ua"
    b"j_g~A;wr9K2O5q-Kq{>VBd6-1)%Rj-Li<1_&Y}xa*vcP~I;zqnQj2sK2Z6^SB7Upjp42CJ-InK#5JrZ2g|mJiX`2@hb3(pn^yexc"
    b"YV`*1>=LFGP=kw(kLR>t$QFanRi+be>5}ANvBb!W#jB4GS8znd05%U6+B<MB@W8u?4YlV_b|S`TB?KNvS*EvKqiZtKgGV0ze0Yz-"
    b"Ys#3-(n<rgP*j3BjXXIl?>2|>*BoLD512467^r5D$|O29f&G|yVOG)5WkVNRf^xGyIc60!B<fv;AnUEtnV9!{p%p10PS2#MVM_ub"
    b"-AjrfV*^}yXifMRYzXjU3@n|dnG`joK@kGO>Y-9L@i0#B>jMyi(~=-+39b1`;(7|LZdMp-1?DA79^PKCHZNiv8)Cb7NDADIcR3;("
    b"te1H2b`n~(PT`975gDDYc?uJ)HT%6nr}v=%*k3vYV@Tlyu`bA=E0C|e`|-#{DJtz8QZt3GOi{sDCp9DbmWkW@@SGy!L&G#Ub{+@c"
    b"EQi4uWx=<OYc8?*V(@X|_2_Y>7QP<^@zd4e1n=0m69g2s^q!4cgi%iL`e<cN#NdO{B`#GI)$u^RYvu8DcvcFV=OF*ih~>Q^KC5kt"
    b"`TVAI1dIzxVEh5)0K(S2KzG=Gco7sO93)QqR~MUmc&J?T!ig*}kf=`Te{MVx*tx4<CkoVPL&!?Xo$4>tHmPIa36vz6SISe#ed%!<"
    b"#l`b0qG0U)K1IwZ_4O|hAQ=UPCYlX}0*G*)7Vgw^t)V~$Z^=@xtSqPCEGxIys%}auu3(X~mMZHjf>L1xVGK!_<FyDM70_K3aMv;5"
    b"JRpIkz!l0Bg%doPDz}<DyJSs<tRV%-at=o*51QdUj5!r~Hpt(Z@MKETNeAr!eu|rks(+QPeu{3C9npi_x4z>*Ji?=(o(fI~g_Fgl"
    b"n+h+tfJ2f>Xd$;G{IFSDR`ck1w@;IzBl?JfB_1YGsC;s#6rIcjS=+>L8Z%>v56~NWxw6o(+}rR{blh|m>2t>{dlRfW;t1$t=>`7&"
    b">Ag%bZT$a~3ijk4>ZDKzBIQN_Zz@#-kDpNNi`U-}RDS&qzWRz%tQJ)JFFgN!8V`s(Lt~|s0Zzf(`!JQqW<$C-coV%HsCu!vM0?R9"
    b"$43;~R#QI7_Qs0$6Nf(yJ9QBC%Mx`tY$7rzEn%Q51PWp$&HU>riuas~8Y_9Cb#V32aMh~_bt(B$+k8D6Sr76y3b;U)4t1*7hM|)N"
    b"ywwWxPUH^$uR#FKbR;C3ch8y%Xnzn_q~sMzJ6OmWWH1^`r5snd94fr6Y{f6TwJ2(ls#)zQ8qsDD9D;A@8Y(AyJW@tmC@8}f<p5+T"
    b"m6PU&KyfH;JJe0i$Ae=8$xIGn0Hk4Lux0u>$Yfwx=^XiLBRXDdMY1=CSNxq_w4)P)BR<Y*Cp$-MB#rb$8R_#sJ<wvH-fwH$MPFyM"
    b"5Bck3RWJv|bAIbcVgBlgF;wu4ABDtlg^_pdC5~O)?$9`X$?m9P<xD}s94bh)@yc=v=evr}8*y|~q{LDM9c)f~P_XdKm=8t<oI<U!"
    b"d#cs6LoLmv=?PWvhe$DgtaQf1r@tCStx_4QlqinUk@io~Gd--7vf6Q|t#9ctMa)rY7S~#-gw2WPCI5L<`)AxqR+M~6JyXG&U%#d_"
    b"Tijaz#4ma5*FW~3o@}ko80U`s>MD+6>BmPa;3JD@2%>GUKiZU0mx?|zDqF!m@(U`XuJ}(&TdV)<_+ADW2GVex@6uRs3J}DGc@Q71"
    b"s<Vt5zb$?!h~U{f3J-+Ir?QQFLbxbNq{UD`=#E7|i*PVwi>mi$LYbIvv|62Nzk99yfYUTiqB*h*H*9i-AC}AbjJ#T6Xi}l^g5QAd"
    b"L+CH$8#W`9A>%FMx{E3R@m4~inW9gs3FGviDmXcg!iu83e?<1c1h7vs2r6_Oi?XrUZ<EG~LNQs)U<YWo8f}GaKK#;b@*;{W7^7A*"
    b"VT57T?d;j-zvyH$S{VzssEyZ)p<Ai51*$SKngJ%}kouJzHWdo3lwuY$^4X*%5Wvt#9oPsF3=PB*1Is?Jewz7rjZ3^z#k*lRQ*EcW"
    b"5^gfkYz(3M>lvqdIXpy;p44}EY60*qkXE7;i{6zZ(UQjnO2^JJb_G8evjm>_GM2uRIRSlQNI#Y}CTs|yW|CQ?GFTeHUQDEP-0#M4"
    b"4g9DmFNe8?&xoO~EHZ(FHI)P+&j%f3h-`O4dwJK{15iO5wAGZ8C?w9L3i%H5nJ7W82fiT08(|!MVKMKLH-6M47!hT~OFRLQCvk4M"
    b"6(~}U!&lD~85f$Opffe*?)}kMIuh)IK$R(EJb6wI(O1U$6rhy%E5wn5-$r;v2RnTcUEbWl7J3TcbQe2r0yd7T1@aCiOQgo-T>@?}"
    b"@a@Vo)%Ui5Bs_YgauiP~_~8g9YLk0S3+s$?1Q0nKQg_~baI60i0Q;{?>g#_-UYFI^FZgxRx;Z-i3BH|ha+A{)-raE^^mm%NI?lxP"
    b"HHh~0r}o~`K6`IiOS^sVT{&g%eK~G#_BP>IbOc$#_LZIQUtV^0F6^yaJvuT3+0B-{mv+qAW6W+TE_GL<9jyCPzYB%xn_>){A~8h#"
    b"hO6+!sxM}i!`w1Spp3<VCk=+>%yQ;X<m`ybh(1D&1wx!SghU4OQaMN{V4v&;+ZRK(!l_QI6J|_Xx4bCXCD5lROcb72Ko%P9v6a8;"
    b"X|bdrKdPcoQtS)uU!~n#a<mm4jFN3a$zL2|Gv7YzwHxozb7QHcLp}kSEkllo&4)2U^S>ECB=T>io<GH0%UhUhe1jfqQ(E(sSfN4t"
    b"yFpo1a0$B@q1}3n({4SILG8)dZxOIDu4G}>OZXSaxZ@M@_)>U$R{Z28a^n3w3cfBEL%&(tFZ(((KAZVMlc*Nd(JVHufBuCbDwqAf"
    b"eq&QPiJpgeaFlDUSS-fwXT?n^rXn5C(xK`J^^ZfAnNkrzW2q>rwQ`YIor1aY5%a)O*?+@G3n=OMIk!|S3zboz&oKOevLMxla2PnN"
    b"kg;sJlsLYVsP3r3ft|PTGdL0V1j&aMILAAU(`Y!Q%puCS(Pg{m__*nWVT4Y=cuNuxH=*|spA3R+Ixace7f(q!J^&(xZ~sBxs;BC;"
    b"iuO8iuaX53G4T3LJ@o$g6cyso&Ix>hw}U@oFfMc7ARMunmu|(tZidr%++z$ttbaeQ#6)fNR9F$xRSEPYfj((*A6FC!<<VCT3p$T-"
    b"@9^Rdk!7ipM3%)$99jBS#ieXHTg@KDN{uS7#yhuoWC{Ojtt#5~&jn@iguT9x<mE-6HtS2a%T^x6$2vEMi9V!VsQF-t!%pcqqW}gd"
    b"$au$?1SFPsBXK7J(JjP`$Dk+psTUg_wUDwVL{}ADgkc@U4#|(O=*fQMkBl2w!X6&v{b8mM<_Iy^VKL_cZ9Z5z7$aO(#3A8<?&sZf"
    b"h&v?c=_=yZQ`Rz=k>FslMq-t!1m_>yz&Vzs{<*Exi7fSETd5cWSbTSqxGkszLkBfa%Mc^}F#vcPL(wy;_fY^jN&-ZkCCp6{-;&?j"
    b"iC7S#QjlNosJ~kv?DsA^g?_J*Jnp1cBv-%b<~mnb@yjgCC>|21z48~gKo3tPMiP~jwg*ObkR4azCh9~m6U1)3-owW}-7^PR&~6TX"
    b"(`B@r#E?>C$>s*4L*k6a;UIw?D#|#S76)7DXUB?H_xr6)gqHtcYhh*KZym=`0#OfM;3lu)!+*T3J%yFT^^24&naE%-D&J>1_oedU"
    b"c*mZ$lc3(Vubb`YSqneEh?ktp13jE_9GaLMe8_^$SgkC~mNzueuc6SoYN+l|`FNmDLQ6B|6y5I?+Reu0Wr0uAY|l+iKfxZ$;m*v_"
    b"sS=psarYrJ##%znGcMftgHcHyvv7=z96>>lQ_PQDa~Y1c#oE<?aoaxTSQN+s$CWw^SNCBcBRpY_=RJ(LC87D)Fi8`BWjVgDqK|=Y"
    b"QyKbl7^H@o9TD-CLy7{#F$2&yE5bsd5-<{SC5<w}M-D$bvm<X<P-d2^7_MN2Yy>d;u-BnhjxNAR(Ww<Pj>GcSkp!RxMgVP~gnzsh"
    b"aH){k33WA$HEd<~%!#v)IAZz}7dbEbrkhB&kvAK(^{j{Nn-pWt!@3qxWKRvpaNU(>fQq5~kal&<neD~}sr4|fluH9c1}=l~E)Ixg"
    b"Xs$K<et-@exYDdukUpaTMuVFyhhET;=SZHEAC8_Jz>_p(&nai|X-0%1VXw9Y$SS&88L_Ca6b^yx&qQnp<QRKaH1LFSF%z;I_Az!;"
    b"k1&Evl#zt_ljIH_kHXAQtQf-_d^E3hjKvu8k&uqwULkV!W~;b(fz4+ggY^jM5c7fBV-dYl*-&UOVFTY#avZPQ5d9!?^C>c9+pyo%"
    b"s364734SQ)VJt2=<zbpyP?V0Aqf;I7yq75uf^kx!kx|HUTfW836}|RR6eRCBVel{AWD_EfZE;=?Ou9~KI%B6EgVEbdosH0e^qqQI"
    b"^@PB{r0a!7>y#}iy^Nn6rxciSF0^_0xDfd_@N?!pWN*l+O$}0bP=`!NPC56+$R-RdDGeI;3u6K>zgzw_i|Sl~IDVjLXCk~41u})l"
    b"Xc|o(0K{M^N2zPBR_mn_wm~|ADWo5W;xAA|alSKwC<w8OW5?$H6AJ}r1$A%ZmHh)wPbMaL49rtNBTU|aSOWw3A6Iw5ackRXQ~gBV"
    b"sQz>X7OD~g5S@In@rY=_&e3R{AG-pgw7(5Ceyno8DG5T*Aby8T6<x5&Qq-QTM|Qd#CLn`5b_8cpx{kAW!eaL+G}m7{Dcp2ZB;Iy!"
    b"I@h<UE#+bU8Gf$R?X~sJb^o?^*Q7K)-KKukxNTk}H=)eYa>$MN0z+7q4B?a8h%n^%9sVyd=(q_Kyjm5(w<0?cX)40b?po(<1>?by"
    b"`V7=3BDouf97I)j-QjXwPj&AuyVk;1eH_#5QFy3bWqoheSLmwBaRtO-CX*0bZD1R#kuH+D*UxSmy_VkX-MsBwwv}Mt^8MRS-pkn5"
    b"M3SGnpW{a}F>bOKO}(DFx@om9^_%O<q)bpGs_7`IIdxx7%z9Dl^x@MGQ^-=-(Re6G2BdcCshjJze%ooj*SqbW-fQ1>dhJ$#yeU1^"
    b"=jLTwZ#0{jx~iQ37`uOoIPmpwIvSM0eE~}leSAYgbRX&Jb`uz@^bd9F_g<3^96P}a54-sq-#VwQ4>>nwIf`I?2F<2@0Wou*s})ZZ"
    b"8uA^@m1-zs`!AsWQDS{&MD^6!<xTT_yTwsAX@%kr8Wv_bB;8Kx5NB9XtDe|ieC;jK>$TZ%L;-7bStu#2JvFqR&GhkdV(8P+-1^h;"
    b"?Gqg5VatLN9=@IRd~U3s(wW$^QA)f{i7N`?AwHKONJr*ijVbRuh7%OU&QMB#)6mE=CJPXttRcDx+8CCY!&Dg5jPIa|n3MUqF^gGV"
    b"m3MZqQ0aUgCPl9RFEEa{jVV}Cc%DkpX3F_7#+0{$zTz!ju(ssT%GzRDB|c5xc9+$;dEP})2ukRL3lEK@fyol6v~v1lulj^a(BT46"
    b"H%f7A5;^AA%HcRt75S^j8+60faUY@v?v)*vZS4Y?Jq5>zG#IxasJ&pgD6e>c?6(y3Rs!#i!PO9LHnccm8xHKD&z}9F<^FviXw6Rt"
    b"Cbf6yzlx&$L?o6>6LY$3x3q$|!Y*jn?T_uA_V%*TzsNu%ecB>0deQ1Pr*>4Z9cQThr&cY$92CbV<znfiHhx(%Umg!mjKOhbJU)5("
    b"vQjli$HnsTQRNs~aGsp}Z}1nK43<!Rq>IqJ_A2;Ghl$TS4_T-J1)ZTtYw3TJ1z_76yEw%KXjLXon3*ertsqZI`5~fUWlby$t3kNn"
    b"?XJ+fxzhgke`#07>O0`$!m`Z8cVlJI@sVm<gEhbd0H1d+A1a4=XoylQ4>42<hP4~6**wYL)#zNtAq~+f8Fg?o(>1jw?Chwn>3oEZ"
    b"Vz9D?`G4~?Kf{rgfYN(S*tT1gz2bMGvDDo%g$mzFyWGlZsh0h?5Wk!F`_de{;&-FPTszgXCR6$F7z_1?M#Ym7K6&5O+juzipK;Z;"
    b"13beNPuo~>E`C(;$Cdx%*&j)?u2O7+b_^vH2?xzGX*C5aLt_^*{;wKod|<gbSg^AZ?iv(N8`D{eq^X)Q!5D?E=x)8_1eK=&f*q|a"
    b"obiIS7#3h71~7Eq$#gn7Bja-NQ$ewqQNv!MGcQ0uRRT{$VVwUfl;iktukh&{3W(;2qrZ^AmotXLHAPe_pIlx1pkSGrV|lqtL=c!8"
    b"AbX&ITLj6A0Mj6FB^pK6Pde74?E!&*>Mf+)103Zs){mb%Wj%nC^tR|PltHv!4hMgs$7ni+{{~;-T-vw=3bQHr1PhRvgKs*{<%30>"
    b"g|T#|wzn6HD&cmB1w_5-VS`%WHB6Wl^9~0%K^;TFOAy|v!RR$cRul4jIDs=gMF&=?3iLC=rBe%YVo=t2nhQ}l9H4@`J*<n@VFgTJ"
    b"P(tOxC8a62SK}A0t)v^C!upuujh@u4jI{%m6ftlg&<PYiAQiI`G3#-PF7IM&<oK%q5lw<7aiGpt!ckaGe=agy`3dS9@gv&LC6GhR"
    b"<VHf`NsWc1nis-=yLoecyB*K~ox*uFsP&J(O$jwnj4u!-RON*2MX{zpgrO+U_$cV)jd#T=2FRwS><wCWL~?d96Wf^LyB@?-MJ-OT"
    b"g}DyeZ67M^AXe*?R&j?H%M^+@%`N0K^cnOlEQ9^1O@})zqX+mt9ea!<rfc})w-F0R++C?676`7(E1R2T%U+(d_&DM8E*gqSxS7;r"
    b"P@zosHi{3jGrCz;<~CZ>XP?r=r4n8+@<r`*J7WzMk1?tLi3Q~q_j`-xW89kzrE6K3?4tPa_N@TPzR>=a<|)CeO?Kd-#l?g5p2gvJ"
    b"*J#B^{w$&IwNvhs#qsBeIw+2G%FUjTCR%jc;E5);evSrV9|2{<Y1>!~G8XVZbUTqZ7OM0^?a4m00}c>)Kw=dicFj?qgHBFXLLI=l"
    b"A!&wq^O8{_XHV3cjDzUQ_1u~<!cd5>wDm$}4-`$oB1Tj>Al+LtR56Ia*1TWx@#B=`T9PwwKXy-w#d4u@dwg7~6mBp2CzYd0q1(JF"
    b")sD+P5;!s}!ziTCU?TJwi40@ssOhQ%Xd;`@5*25%eerByEWQVyg~d5a-&7AKR-zYD&`t<$73d8L1%3yM27tiuO6u=u(Wq2MYI>>~"
    b"4TfYq8WzU-*8M^Op215<=1L2Ti!cc>kJmD}ik?uwrydc8%cByI(SH9Uqsowmr!U9GqSwp#G-h=tjZ10Sju_eOS5v16fU@S$O%OFa"
    b"*+T3hF;i}@La&3<8oL8--TETeTH%4jV96gMHMJKSqZ^o%8&Y)b)b6Duq!Ey0D|@ERp}bB4U$UyqOD?aOf&sChxVLR^g$N9R>4Wl_"
    b"7`%ve6h(@s=uD^18rScmBaQAFzi5(qApvM5t<~?Az3}<0XM(e5u>gOSIs4AqdE&UK;kdrHQ<E=CJOv6`(jh+J$U*Ijq%Sgh$Be>>"
    b"YsPwH*;pXdp1GJ{8U+eGiJ5e4%|$&9+2?s@Upx!Jp7R}!L(ApL-dJ<7zo>0V>@q*ZD@7i3%0B`zQtQGFfo6&<4rTam7J*`nqk}x-"
    b"KJB$ew<Z*TSl0d*w0E@cDPxZ&qog5tVZ??>p^RSpT>sST;H?t27NL>Q(nBId=|+mtNeWPW6gc9<m<Rru1!jyWqXWvq;nns(w#owj"
    b">R5Ek0>V7aQnvJ`C`^4=N|>nzCpTg8!<$rOLK87Ybo|`cZIY#2d81JbL+$SR{q@bKYb{Lz&v0ftcoVxVb(8p{Jw#`<&{#9cxbtZk"
    b"^IHEji7DH700DyZcnx@zH!_{!${Ltq>Jz1Zr=+>k&f+x1co8?FQtV3Muu`Y~2qTC|kx$IXzx7C+a)@emxS1^HvT{UI{3E6@8k{IZ"
    b"-?ORE)Qgv)r!h^*%w8}w)P3}BE_GPyojz=NdjF!)y7@%cm~_3|xNcnDoa;9|y?gOF^+#CvzihTh$?3`b{o9jbrJS2t-_a9kQ`Vpa"
    b"T@e9qEKph{);O}TOM%GQqN(5QXd?7CPt<!8Es0t!OzMW=6IpG)UOD!P^T<sNG<>EG#MuFkEJ8sxSsBZzHQXgjhh-+1+fagmK}t&<"
    b")QTad$6!PSLNQQXI*o;1)A*8Jin=IEhJ#xlR|EOYh9;m+6{WIhZx_m1n<!JUK^GN|)d{F0h%l1?q|!z+v@M8!#Pa5?F@bpzzVA;t"
    b"I6fgdL2nSnH-6~&toBn*(mU*|kNl(-<J=ys?w3`3rSXHhevo*W*yTNy=1nO|LyGx7+WAPEkf8VxQsx49MN|l=P`uW{a4M)&3P$(-"
    b";8@b?PmiabjFU;0sKKMd8Ax1C0tZbiSw_VimyW+?@*@)sCex|mvRXMwWm6pCH;`~#ej+UtH`U^4adTAM)=r#u;>vJb<-+6!Xts$L"
    b"HPl5;@N<|HR8GvPEV?>~n-rl8Ascu0E|mPKAr8ik=6e|S7zG4h%tw#N878wr3w^X95}7sb7Mz%bUtUAqSJc>AJoolu-h_n$gF+^t"
    b"+8$*b8%<F_xS*t3h;3wf80$_jJG#Lf*(Q612t5ksO#}cra~BTu5&9q7t2s)`28!T(6GbOiygh~k>uk2KDuQ)3QUT#CEgia<Ve*fk"
    b"(=~{8@Md!)H`-G+njm|Lv@C#$k29H2!gIA>6f2aU$;bA4OdrqxZ_w4a7?M5M5-7^8mHeY|9J^Gmg|-YV`(Wz6IweMj!9~0zvWX=~"
    b"){T3QW2S|Z1X5J^&SDbt(Cxx#BmBzL>j1_?gf(H|*Gl-KkTeIc71NF6gtE__fT~dyA`!kMRr)AKkuLVQ5Oja0YwlUL>+PuJqoXjo"
    b"{v#4bCI$})C-KnrU5_*6tredvFB7dJL!-~vE~U29I&ZUrnNTovTp6$lsY&=iup)v<XT*6}X7B3#>NiZ*NN_0kl960AF7sN)6`6UJ"
    b"<^~j(ow%ASGWCkXx=m^>;3T)d_B7X~_5!d3Hrq-x7%8Qs3*oK&Rcy_BnM}h}B6Cx=VC03CgG${|!XYpOS$s4gAMSEO1e{o4P^cC1"
    b"S|A%*G9;qEC__ukZN9a0CXM~Nj@K|?C?s{(GQx}aXV5^KkZUYVOw)uD)N2(!^;8nyjS*E$^PEEbhozr^2SJdG*vnnlzik|T>g@(3"
    b"*slO4hJRbU0VhwIg+31UEUnTOMZ*rW`s9#HiKC<KX$<r~g0Zo8#oTh{=s}V&LIuU8)4<*b9PeKxT>2dlSK`X25&hafwHVj#|8rKg"
    b"V1-h`!{w00wB#c^g3`SWA0$UwA7pqC&SNFgdT1b(uaRQGjaZ(M@W=iueLLYqs!;0@^<1QiDzkXG0aLg?z|i%kuyxK-W8Buy#0cBb"
    b"#oe{ELDc(~jgRde{RD-tu)#(6*hbU|Bm!%=cMFG^PrX8~C756M+Dd-*oK6mOyps6=DQpubSizMN4|hb?!*5%Q3W<*R!D^I%j<9^F"
    b"%FOwR>5_L*GLc2t(=H10MBmMj*8kaE|1-MO{fg%n_|kd%vxI;ZV<^Ex^3M}oU{IXdC@rzLEp(_qwyHWd6sJ@!x97MTtyWKmddWix"
    b"(QKJ%mZqI(iL$M*npvJ5|7{bg(sw<e4objF9cTPc&26vU01gtf2(sAkPff4CK7(`2vh1Ft#YXlRZS|)|n><kB^l@QbV7^&UHlnwI"
    b"(%}8yym<foM2dT#xB*76{8Q7)w?J_d>mTfbt^ZHVpD^Dqe*NhY29|M^mvR60rkiCJLYbVLSHgox^2)h^%9^<Wr>q&uU}jLdNSx$k"
    b"IUtt#*<laEJv0yTjqNHGr-2Af3(1X$q6Fp3ebqk@hm>}GYqBtAm<P(!+O<p<eJmChx%l)yU*BG|Z#zw`(e9HjtKd8>hB-F;Cn@ft"
    b"b=4s$PZLf?LTx8(vWNE6Twx*^0j$upp{j}RBd)GGH|#5s*RD;ALPHCq9<9-8Qd{EMVPH-TG%iBB+?Ce5z0@2yHiNkOV8YpERUl9t"
    b"a|P#W>xVdQJ8JaPpqlL$tp&Tq08i$q<oj-#OC^yWj!o*0bADz~zGp|N*tHfz;m*DDzC+-vuBBR?e)Hz~y4}20y<Di!cm<Mmj0y}f"
    b"uCq^Dye;(@&sOGQ_@qyN#Hy>N)I`Edo)}%)nco+)@Sl?067ajgJacfWoS3$5M3vE@A$mlkU$<}cbNB<q6B%m|<o1myr+<X%P5t6a"
    b"@(BF07qMl7_=;L5#o!qO4e21%-rn_3wFlS6EUyF0bu>8cVw?hOkyj)>E|s%v`H#AAdQi&8HB~;<mcxasv(E&!S9*C`#F)Hu@}Vi8"
    b"Xy}FDJi$7h3%ziGpv$Q3@z@`&kvr99=GY}A^r>7Fa;@N2g$8~@I%bb3shVjx>y;V>DR#mILT_(w8<+ZJ=NeY}Kecp8<S&T#KlDCi"
    b"2$(LPh{RQe==A#5zO4532n*JbpsiSf@)nfpsffrS$KND_24(V31JfP6R0-TnXNixHKZ(-fl!C6w7x%~hk;PuSVmdI|`hy=~mWCN9"
    b"#-voo#=@_iS)lz=S#`aW_v4G@+7<WByuh-4YDr8{I+QQ{VaHuWuPDp*NS{8kYqZXeFvF+RX@Zk!3VpI|osp-LRj2uAjzo9-IIbsj"
    b"{FAmy=12z|EG4#5ryk<=s5vFnaUJ>^ckvI{!|O4kWnn--uGMjcjS;M2S~KkT4dwCTy>r#QY+tpnksrs@LMKLjIeq$>Iy97(I}702"
    b"H3hEmZeRLqX%EGG<>*xFcCK@m?T_tCt<^d2z&g}Ec3SNl?NjF#mSf-Zu_f>e=(beoUVN6$#6#Ze$aO2QzkkFz>{^Snl{K39_QK8X"
    b"UCvYTcy`GCZB6bCZmu~Dv4#<``L>@Pvz4tzWT`E!g}kG?l~!O2?Ew13{g-@&Czi|3QK&+HwA=*<Mh9$(%pUFtw>{QALRT;{#--$F"
    b"g290hkflq|!FpWiUS1aDtdj%)Y>u}5+pAVz?EM;`Mwknut@79eYH}YyWYg>c1^EW4#8|pWW!M*nL@)pmGp$B9k$g?(aIR%)hJytl"
    b"B|sY@;)_E;qnNw_6B~2J#XyL$0Y48yYtKWV7XjI$+v&DBqyYLC0!o3;2ZR}|+ts_5di%OnFQIulx?<)ZWQS3+&(M8g97AJ9Az!G>"
    b"CsbrL)K~T+T@Qw?{%GQL8fa8b;g@t>9et?-UAp>IH-Qji#Skv=K=tDbAQRH3K{b`~<{{<{gEW;~I3~9%6?oWHfF?L*RD!*UE8Xaz"
    b"H!;tiVxEmHN-pbNCElmK>(UbaU(9@!{s{`{Wa3bW%Mv%HNDIm~DwhNk%W5*nf|QZf9>~f)==k4|=AyhVXvyfk!g=AWaM3S(>=#;X"
    b"!4C)v?6TWCKkI7`_RKXVLC1f*<p@POqTbW)8XC`%$A5;R9ia&qydp(?1s+5dhKr{(MY0-Z<Pi?T_6V;%x|JN_U*)4CI&M(>9BeVt"
    b"61<$s21NEGQWV5I8<~M;Sxtm>poo1t(|9AdkxX%khKFnsU~vGVu&<)J*a8MZp3S7Bd+(Yi8Yd~bwss$PLyID^xO34~qleSbdJZ=d"
    b"bDE81JHfF|{jpBBj#V(4eaAYD87m_`7i~3ZtR8a<HxjL&VlzCoqp%gO{V3a%D8j(3!UZB7ZZE4C)ny|0G_<PhM~aGHExtrot%_W2"
    b"fi5tbSE+OqW9Su6*8ag+5;)0-6nn{pbH+e842hjL6zCOt%u}r9Q980hqipyvVF#eS0sS+lPM9<LI|ROea0D~_Pdp1*!@22Bg<~}B"
    b"r6O+c%6QDuu`OzNg<0Km;*dloC@YJBIV|{LnvRb-U>hRl3cU0gFiS)+VOF{Z9a}xUB^@0d)>?x^SqR7oAP@Yf;^H4*v{T^b@W1I9"
    b"p!p{a>nrg?%S(@y)oKc*xL&{m`AJQ6A&g^oULc#JEI#7{aq3h};6pFNmHC_^k|k9|Dh_G_FV#|~cs4pJl|uC%WT)u|FN;yRSOsX|"
    b"mDl%!pT&b-hTGu2ALtV4h^lg*=?Bxx=oIbSJKe*ng71z+jt0M6fJIS&7_Z9LUHiZdOL4vqfi(onso@0e7Y9$YPYB657>X|K#RG)i"
    b"<qUnr-#7_@fPqlpK`nroirZ3yEfVUWe6al;)gA)X9`>!~QPbDRfOd8ms=2jKbzq15i|E1o<u&$ZClu;v5BZnc)<dW*53ZeJf(S@h"
    b"ST86<hk?#Hq0@ml2QVLrW++m;Ka|4@OM7ts!Z0!B0<ZODSSoxnv}g9JUJNp%ChdY~V&qsGJ|PuKbWZ9vdX39VII@z!iRT@P$jwK@"
    b"S2Ra>C<|~U&v{lbzyLv`K(~!mq1vrffj?E25W|H_rLP|QEgkKa#`@wM=@i&Q7EKnudxk0+%pM%C@sP<fEiS}>Lz9B`O;&r7L(?}|"
    b"De3#05FP{)Y0oeAq}7wj$}5IR<v9+)25BBG@8DaQfXQ6u2@5=7fu}H4Dnv6GC<lhXoQzE0>_&<P5%Gl1l4M>Kk|B1<G57QrP(oVB"
    b"C9sdemKm>dOh2J8_Jo=3{nCX(Xi#5+mIYEx=gB=#A>w>bg<|AGfD-2o;p27?HZ6^A?al__;HM13GzPKqV<6pE@BoKRMkOl7Kfrfy"
    b"xL>mxe?ePu^+#E0_!sR8XcbM~;0%R_v$=&qP@Gs9!NF4)>JzRS{r9L*@X7WG#<O{Xbv1`|;mwY>qF#Q@h98xRG0#d030pr*S^@Yk"
    b"k~8$-2@Prd;pgLmUC39Kj>m*-UO7Sl1JFbkE=unkDEt&IEE_LZ<enbN%`Rw}?4-CmT0A(Jut509p%?&`Oj3Mv@3gLRw8F#_QTHjt"
    b"cm^xXH#8$(075fMB5C^WC6x>=6(R^a5~l|%pqtVO#eShyUZB7!;)@V><UmAPx=In`OTjx-pVh}2jL`wwWBy(+X!Q{7y~Q6V`<w@E"
    b"`Yo+Odj!{uo^Qj0#51}8_NNCqT(9VY5mwLv=@O7LZt#GkFx(73eiDx#{Kq3xT~?)XXrraY;~?*xnqlo50>pZ`SM<7fex@`fF2vZ@"
    b"MBYV8-DtpfmNX`}mmGUX^Fjp;6`z%0z(mp)<(KvnuY=Ozvktu!7w`f(+Z08i=(;g_t(f!HCP5=X2JNcg6l1I%(u(=deYZ_oO{I+X"
    b"JRmql??-y6Q{TcsOPzZ^k#nZbyr1Qm_@k+dzW2U@#XtJLtN6Rs_I@A5)mM=u?nMH4i>cz@Bd1PNFy;Df=c;pkuD3tjH89d_U+=Wq"
    b"jmyrLc1s6p(xr^W;ZFbXr8?0Oi&1(YOfVgibs_fs2ugD;q0*OUbfM4pG~ler!^;YXg&ui@$VzrptcSIE#6d!RdO9*#bJ_9CHYk93"
    b"tQZe0CIm715fqDhk^k(J;yzOBZd4wu7Nl15RPma33n^tfl?5e>qEj6!VvLO-T!jE(d&M7QaZ#_ZgJvbN^<eX<)8OwI>Jj(G`qW-o"
    b"KkS8zU!flNyQMs`GIU6y(ho_cS-FBCHc63`I#ov-Q=UX;Do&anD*v#hys&7&Ju-EAACQ=`0U0i?GTm=3?U}J+f7%N)6wn*Z+s?<f"
    b"etGjL?iy}6eR62nBG|Ja<>V_*%f;282SP3AGCoamHFrL8bQwfj76atFx(sm&Pf<bq$4_`h^X>s76}Mr!xES<VLbn6#!gn2x!+`s+"
    b")Wx0GNM8<T-*s`hCD@gsquf<{%2AbK8<-~D&jwm}5G@eh1nNI*t1mj#G30<gG6NNvWRq@S1#^_j6K1$Rr$y9#Z1+0ocHRE9-Mquc"
    b"$ydN~)e4+(biw_&J~iNNxv5h>tg-(z#?C_0Bhi;MYuZYPfG*{hJ4})ZXrh3<cw4<k`EU?k|3=%t&qkA57}0{0RRSAUf{?bm%@11B"
    b"_b=#lUTJ9InZx}}6R}6T7~$zJgvX5!W~&dJWg#a1sJR^erW7lSu%gfqS`U|sHI&eLtxhXT(3g(Mn7MSs`ZpB&7Um-i<-Gs4qqt6F"
    b"Lcv7a(2YOvvUeBnh1+6x{j48y(hpXO`7ksuPL^bA+Hh(u#r=EB#6wUDvl=YfvRS~|X(9M1c37x=hl3;zC9gGRvxqM&-^rj4Y+ied"
    b"Gp+sF>H2;<B8$lcIdDz}eSOzy(xD3P{%4QI6UPV1krS>QBK_O!_c&EdUEsCoJ??iK*K8rq&!AVoXpQWOyyuu-Ml|6)Z?*fK^J^Uk"
    b"CgvvLT0DFgPUIYa>q}AbovBeiI*u)1Qy{X~S3_r&6vt{~EtOXukaP6<_BI;*n>7@o++b!86rg{hrDFj9Txrc-vmjC~cqwfB(}clE"
    b"8*&a%0~&~EqxF2Lv}3G+a2Kw$9Kjg`g6RXncp67EA9D?gBq16VBn2hxv41ilB;x6cZm@xqApz>RY-u1g1XW<ff~+kkN=kjj3*J<>"
    b"(eI}?#udJ1<5=;o-K{p;rK8j?NsyQe5+vEj0D`>4640uF7wc$*6G>h}1MvO9B$e&eo44F3Bhl<hD{EKQ8RLYQff-C~19CUoywXko"
    b"6w1u3L7u5hfRUe?8!i++)=6Sze|;{!m1wz{1hP#5o^%Ypb>8dTe%6~8ZS+Z^JrRWbey0hNM)LwtfjeY4BD<e)1ZLPv{J}HFTZEjy"
    b"tj6Hf8JKv*o-d~XL(_4_Tp$c@J#5XfAY;=9^EAX~Qcw&afVD>QWQnZMq#!2~`LIttX<#rugFM}oNEcBhWwf;Ve$Hj~qMr3aX43PO"
    b"Boq{Y!3&bA2-KByp`Fl$$BnfCEQIMPGTZ`_k_b$-GRNqh7nA15W7$gDFXR;R`=LOGjGN(=KlFbiZw~^>Y0qUFxnR|>iVF2~7%nyA"
    b"b@nFCaX4Y{nBayC=!YxdN2U@Sj&7qVAx1)v|Eds2sQpx5BCeBqfrqLqmV!|JA-8w0gSbeh-rf-tFH8xxt8RH1Z`a4u0p8`}HHf%|"
    b"W~}kkoSG6|&a$`L?m5d|`NM7eQnt>dmgq*4fJ~G-xF+Kg1FeounN;zPi6j4`tg7J#6;54?&S_B^lYmFD?r+OUSjU8Nl=wx7mO=pD"
    b"Q)j2#r9c(xj%JqY&eY8&VWbkqwG5IFNd79bnC*RT<TOy8m|0IH2)PNFb3As+r_XvymBRmXUl}~1ak*ED&7q!Rc>?o4$v3N!MY%Fz"
    b"v){2*a2w%0LXt{7NPCiFZb^nDw#|BEBgI^PxM$Xt{WBq@lw7;@;8M<N9(~n=<d!rE95t+-!sX2o!f>}n`o*)7A2V#PlvGK3p*XOa"
    b"i;=>hNXAp5=5p*v&WjN^&YZ2CG!Zj=$@oFZIOLc;_65vn3W^+g{NQn(V*KVf<Q>M^As=gLQhZL{L1L3~Z4ECKFhm($M+Q{%N^Ifr"
    b"7(;sCq3n*Gl4imXnB0nFRGYNO`!FGeq2Yq~+9@})Y-x;&&a9MbyO)<4jgnJoC??ak%q=#CczBwj#n*^n6OhUXRE7rlvgQ;;2=gLI"
    b"S0ZnEgU6$Hw~cfCuF<<y4@t#xagUSC8s;{gQQalHS46USrvkk@k#K9UE4(}|QUcsck?(O2K!9~j5pCxHLwQrxm=;M#7Gn?#?`C+9"
    b"9{*~U{EF^<;!JGeT~a(@)tDJ`2m{1NF(qQE|AJ=Pp05m<tBTAAPo{e+^x)(+k>eFY&TH&i=#T?W*r^6P^1Pj8w4+dvBdBjvlrOr$"
    b"k2vhnOFuD2;O)|~g)>F;9XZnJCfc0G1tbD4mPxGOd8ovoT|~T30*Q22+|+DH;oMWe%u~^n8*_>&sb*CP6DijZ#X3x@7jvDKu!8d<"
    b"=lC(e#VrPM1{pe6hWM6&z?7Ce<`xP#j*Al=6QuF}D^3baF~P_^!U#K3;d#XgS<6X%ZR#{JZhP7*lPzwJh5^lAN(3<9UR{)d>g7;%"
    b"8AW$nby)_gSB+%%E-&2q@9AO|!{la8i<{c<AK75wb9hq>!obt96$DWPAxKDo7zaTKAs8B2{#C|brOF@KV9<4VGxiB5?7vVR>g3qu"
    b"Q=1pK4xlPGb@ICr{@66XdG=UM?{b6-d;+1_Skudw5ST#_UWQNZ0G2aKgsI;Ouc>dYF+m>e*fTT0*F)uakJE9F^IP}5e#6Dt=W9tC"
    b"f>;-#kjYi3I!c*-&5*_u-T3^?EP#z*h)og9F`)ONwchRA6g7&V($}xiAmCU_3#ZJP{g}zpyIvpP9EAdNX^L|?Fmnqw<kcD&`6CD^"
    b"6psc2-I$ID3qdO%g#O9G4tP&`L6d!6jP_=)UmwTC1ZV!5PQf5^Fvy(WJ}ul*v0BW=M3M<drsN2sb+ST@@BJtf<)(QVy_AtE!<Ifv"
    b"gpkfrq@UxWBH1Rs5)%@E+Mi8shiB1Gnh=c`m$3On?F-Z$&5I=vZCQZ<Bc)+VFx*20B;QTd6h~~j;p}b{&jm{c)jXqw*bm~I72|{*"
    b"+}rV=t=oGQDRYdz?B^h=^3#9Swc~10n>!pO4gkQtGlzb%E6jaIDxCN!<knLdT@mJJRLl|t5xdY}Vgg=-gljJ^fuH4)&a#0NT)$`y"
    b"&;HS*blE~?LIu++O=ccmT1%6>J~*}|iNhdONu5Y&6D9G0vo=S1R}<YYFj}APJHICSq5CW^ALF_nW{|$v#^G@zZK&ST@woS35@8W|"
    b"7RsFAKHN$1Ym6V3ce}WcLso|{5#vY1^MLnKo(rXL!9x8a9A)@Ok_nh_1o?j6^9&1v5MhFToq)SgqJmQKi!b`V^}<Tkcdtjk39=95"
    b"WPW3FwF(9C_=V*_=_rfi$5R-{dfn#rt^T&tzQpvK7ky!#DdK^M+pc_+Q3t2Tvq4H2AlofwR2TW}O_sjKn>(px%3p&wLcY;<m^2O!"
    b"zQZvx;Ma)<Z+0XT+X5bMbFQ5WTlb)9IgKK&=P{cJW##oFi~6Hi49LCC6-_!Ul&2qN5LR9BZ`opy6yIO0X;Y|;2w(75xGolkZ|%;J"
    b"=)B7Ha#b%KpXjyn%Pc!71+y*!M$S2fswwZWuR&luhd-5CbyGgBdbB4Tn+=!zh=n(w;ueh`a*YPAIa;IYK?VgKX-w}qkX$tKqhzJ)"
    b"0?(op4h0nxXw&q{UwJNv8^#%A#f)$-#@rsZgVzIekj3SM22m>^?+l(KKgcUknHq?Ucw<$?7!(-ZMP4UPEOe3n*U`&-sdjX%UHr&u"
    b"6xq03%>&*5ZBW5$$S-{K^5qc}&TB1-jWStV&J+cyxs0W1ES?y)fZMu~vm|6%MwVrv$qT!BhF*JDGcd=(fGn%|^S#rUj2y->NG(bn"
    b"oY_%H*d@t8gf<k`k$!B=Oayu+uQ>lyN~<P9Q^2>%F37G;Ru0ch=v;FjZKfC8Rq^+9Wty@%3gawx2f{ZS-lWvyGz<kt(!y+E_7caZ"
    b"eX_n=ry4UkLFli5H0$Nsa)X(z;3Pv|l~$OB>y>g5i;%jc4n<yRAN%#1CfpHSds!IRt_wW7bet7+v@%eW*AhaklY6eQn0QzVq6Eu4"
    b"`DFmQn3$HHhaVaG)-sU-*viIl1;!cE3Vu8v3s?cd$D(p_Oh_+RrBg+@8q)>MA6xX3tH9B*=kZ1^42lOF7WjwuBz|v;qZgGFf~L;p"
    b"S|++xd&Xp}woaYKgy!+g$~xEjZLiU6tJx@!oy1v0g;rhaH1r_Jx-hv0Y}nO(Ef}L!(^d3it>NED7yB41Lb+^=%_B6j({vHYJqzR;"
    b"YZ5Gt-BiOkVI>xpClamZLXA9ZYh;`09GMLYTQCx_#O7nK_A&Je-mJ@lTW!FwB73(+<MTx1Y9*9URJc?ROR?d;m9tbXd}kNP<(t@0"
    b"xUq;*R>Bg|gvJ0A)t2T0;fAJ$BQ&K@GK?C*5k*webXdp!0uAAj@5H@g<AZn@G7(N7dh$HF6y5q8DSjrnM5BsHhm#sGO?x(q8cjrw"
    b"`XU=>+Bb}-W)5oJdvOsUuc>PXeBk3tYA@MmcmUWpUY=uZ62ZgCLE$C6Q<M{&S$wO-2jM`q^x#B$KJYndaYhbgRe$5ctDU-fkfo@Z"
    b"B7vtuNuKpa^kC$fmDD4#?Uj*ZPjQ-vG=V@i020_(JAfKIQBmx*wO)=$9)-~gAXRu+4aCP?g#@tEBs9ik_f_!2!6!v(UeR}gT8b*<"
    b"R^}w9q(xPFjjuhQTegm}uPGHrB4Z?9I#Z)?LiZx_*Eug#%4@iuid?|&r}`yQ<l0rLEdb0aSGtXlu(4kIX`m=VFKoHj;mh3U;w4K%"
    b"|J=2=1ru~{y2Gis_l=})NEcPh5BS>qSSgdMAhDLP#Zx&OmY5R#m)Vqw8!k{gK?(UMO{VTVYbhSPZz@54cQUJl#DySswL`)Kc@FnJ"
    b">b=I*zIHEa=|lMoZC=8d5a(HOBP*sTc9qoWZ#gyew<@0Z=|=uRxsoSq;|?4{W*VJNF*qkjyJAya(uv@nz7mdSP9~tZPN#+0?H=Q$"
    b"lGS3Y&rVvJ<nGmuK}Ex^*zW2nj?bwcZg`cj2LeOke>X#O=_*8%u;cGw5qlcTC>#Wtek#J|g$iA;m)JJ8upA=lIuALvuFq7?IHJ4^"
    b"_zmA~dcLVhD&|~4t1BwT{B^{Hk+PMmZXIIC3`SVIb!cqTTs2}A6CP_YBc^=%iwt>p+qr7@PARfM>6jc=K~^T)dc~&1rKD6j&s0+;"
    b"r;@E<f*uwQ5|+eaU}0goLk*8A=|I|Xu|1-iIf1Rv-WZT(;x}OR-ptFvMFuV$;EoI?BAK@$<07wH17-f9yP6UEPs<yi;ALti%P-2x"
    b"3uhEw^_YeO<D2Y45*9j)%l<;?k~{{V!*ZEIp&DJ|A<^?iMHM`~;j!q3V-rH#XcJv1+eNp~43Sv$<_$}tFVc87=L@#EQnd94vb<oq"
    b">&=^@l$?lP`@q-h#cg6(V8hEY3A|8KC&>>DRmfkX4c_7<<Uf!C7|dfXbx76l?(Hyzg4lDcEBj1tV>>JH+RR4fusvk0Fi&}|z#~O4"
    b"OeFdccQlTEd{%?E?co%i(d?XY3{{cQ<g;JMs!KzwF1g6?X0;$VsKR5I0&?zjWv?ewZDbjfg^dBYLz_5ZHe@QcYdOW#ISiRK!;IFw"
    b"WffCCvdTCa7tm#F8l&KXk*FzB&MgpsJFR*V-JE<!rYWj09T!&NJks8PH+t5P#r5VzE>mqHGOsbX*=f{R!b=mggY>aZ&fTOuN{^`!"
    b"H|HvLVv=ztV&}N}`gQ3TQ6w$LkE=OKhIsoc`Z2@eU&312186~AKIAci(l+Sv<86>P{njZO36dEgyPjm(I0E=oF`tLOD{>zZItkjr"
    b"!n<R2UxBe)g`(RX21IjVlw+~i1S>WUzx*Wt5BHdgSVr*+1!iDevE3iqf+03?WN<@fVXqiHXq^g;@mlsh;G&2Zf^IYiYjQRR+>F2Z"
    b"dTZWOlJivsEkExO8{fYAM|@Nl)DFI7G6~Bn&_q%K^FTpKf>0rceWsK{X#xQTa1kLx%HvYpRE8XbWIT>eE4&>giwRgI$1Q}EHh$-9"
    b"IGXY`YG}XcnXt+qEA<DPsitD`7rE|=qG?P*$rwGj_98eTmP||+8<gjJ___muiXI3?{v35}LH*A*IV73x9{i}7s^Ad=UXnT}fo8(>"
    b"NrMRR`r3!TMwNbgO=bvbZoa(Fq6yo*rb{5%R*J>!G5jfJ?x`(|2bg&glgP?zN?jAFLms4uqgcraKiif>+$_Z@N|clrY&wSq>Vfq0"
    b"A^(yH>^n|^Fr=Uk?N6V8y-%V{C-iF6UP1@5%IZO1SIW%fcG+tx=gV6)FZ<nDzkR#!IkK-hBAf=27+Z@GIUB$(S(f(WbZ6tdQW}t@"
    b"D*1e=s%#xvAPB`P+Ga$)-6C!S0CRYcE$_X@mf;8&kpR`Bm1r$N?!)`W($UXTV!YSJE^^$>Hbr9cs8tQ+f)y~o)+!>LRI=ttTqdZ>"
    b"^q*j)iD^AW_uB*vHZ^q=cNfp&VB)-DTR=AXAPW!*#|WpV9RfzIY_}uNn-Y7GGwDWne@wBT<ozMPjQu1FtdZkY0o)W$3v^&tdX9nX"
    b"XF2RXtS>;t|G#E}aPnnycpXE|V`7+n*<!bIqnA#lEvk$vMfa?1Tbov_pS)w>VC}kSu7u%~!_1A^*+abs<*E_2(+<~Z8cBqA!5B&&"
    b"<TBoy65b-@bSmUF^oA%_NXhrl$o2A1(;Aw3OUvHfnpKZj_PVVKPJidRdv_bUmP(lI=#685NhayMm@0~=(nxX48MI}{6q-@?$VpRR"
    b"I-D!Amq$<E8SIFZ+?X!>qQqhDNgU>%B95p7Ry<Smi|ox111t{e=h)z09N|OE&2K;MIRBGkqqpgWNB7e+>y2X%YKGxON%=3aOy!fz"
    b"J$*t)B1AtCOqJ`gxm&$`*>2wUFzm&?JnpUPyNUrIU{ToQW=j68!q*hzAgk``jplntjq3Q<E)1z5ybTtq_Y$Lt`6nhBvdVjqRgb?)"
    b"3Z<Z_Nt~Gyyp&<ssdUiDC6i4lo4ia@<v&SC=j1{1dy16JA&BBbLknZRZ0RWDCjwJS{t?re;H#(dzW#ZbTf>20bwd#&h<L9gh1Ft9"
    b"tw>lnHrv7|U6EI0LcQBEO9?6`DzZ%jU`!Z#o+=kg{3xawA}*|^6c*32snvS1z`)|_OYtnu){M`~fzskxHbr8qh>aF10Z-y)#wrhS"
    b"FpNMotEd_|&AWUG<Q+|xcT#w+-_n*d+P5K!QX@qIP74OD{r>&*A@4<J$PjIQ&pse^D!zn3_;V+n`6F)F$QohTYIr<!<f7lWnoz9<"
    b"&_SPpC52_^fxhLgm?xavxYT;$k*JxHToM*VtA#cW&6}&M#&t_FN)AFA13GEg*TxE##3psB#K;Kf<N-anuF@&P8Cq5fsLWhq_JdTM"
    b"!6x1{3rNWpz(;Ky<M8bYC8JR+4FfSV6z9dnq<2fSl?|C&`u$V>HaOSXE0^vnkE@#DXdLm1e?KE*jPZIgbZvV^8A!44Y_-;h#t_bK"
    b"UU~1)GadCbdh?>u(|b2;YXS|!_Dn$jt>Jyn4kuscFDJ&Qv+?4ja8&CS%7vGQjk88|+&wug%pV)=*0fewJXYHmkM!&Y|CP_qu!%{n"
    b"dp2n_x&^G?Iw}+jjn-!V;rqLJx6vv*9?f4qd|9*#m2X!+t~M`QkHhZyMfG#{{LB2yw;z+*MdR_RRr}GcwdP;S*WbqF>%#n_T{}7)"
    b");=x2Hzqf&YT@DA1bS$;zMUL)C)MV8Yjb#hHa*0Czf8{NU+}+4V{pE4Ps%Udf_e2=9h^T_KmVvU#*3pv8fv%pxeNV{zde2im_N(<"
    b"+!p+XBIk`Chb<gSqw)B;do;PCdM5xNW9!}dpzy`|0N+}LLZw<eZ}9lX4=`r+(`q!XT4z<WC4Qf8oI&Hv8FY`F!hGX2TCHm9;#*@3"
    b"?>F<$kLOoEpsBO+kLykO2H=*BAW-Km0`Bn~I=aHI1mM}c+pX2UOsLpn0sa8+5={PdAL*Yf2}7fajqv{$Kjtsplbg-rv4M2~R;UY;"
    b"aNel4t~S-i#kZ?gYjXADV$!&n{5bq^{s_}_R{a4*4`H(K{g3Xq#^=@q+lK~!Tov#=)cryA;nl?ts!#nZ@X_zH$>ZlM8V|!su+r}<"
    b"8Xw~CjQcmQT4u#PIUhG#&?mL|*ywKNUl#D^0luCOpy4y5HJEdx1eo;hk!4&=?avR@M(zB}HqWP4VbVDK;=o*<f37uv5~;1L$A(Gc"
    b"Z#<d=zxaCdWj?r=I$zeG8-@873y5V>YqWs828V_9$$8^yaQ*{G?a2AuxH<m;v-`!lX|x`pTn%d08fTko<%-9DH2>m^0WQMN+2*lI"
    b"_?b{gE{wZ?<?uhCIa7Rx_SXd$$Qjz-%pa@N$K<SvG)3>bNAs(xb+v)<nMAy26B8zw(0UHYyP!v(&o79Usf~8G)(Cw*<6MlKO|3=c"
    b"T0_8I4G3(4^ZST!Ht_wAt1+Mm=l>CKW)f{d<M3zD`c~z6{*3i;6_y87e?m0XXn8n=DQz)M=kh%@+8~@dIR7mgJ1y1=;uX+8;Pe9K"
    b"*@gEo{4qQoO}PIri@^|!9yT`B#|xtM&)3i<tf>!;ivi;i>5bYV`f>^nC!aQ0{|e^o9M@cn;ivbl+Lu=IGcDw^$H%K1Br70W7%K6L"
    b"1}unHV~7hwBCrDEE;xhpL2Cj`;jDH8{Bexm75+IsYkev_RI4|Q#)q4WAN>BpYEL`;HsaFk{-_nYgzMUe_tVGQZUdN7zi2kksvUUv"
    b"0m@A~%#)g(=_9NyU_{eNr`u>C0*v>)>bowoM=1J!`u)>8TI!!?*Zpc6=kMM0v3>T4Osjg<=vBi+@a5h6-^R_eS_gohblx{7_6J<A"
    b"owN3bDh#=?IB!ha-3jz{*0z6pSL<}`?~PUypjtikpaZkh=oHRcP`}Y>H_xDAqtj^9_{=Fx#kfP=v~hh+8XwxtZWYE4BZ1@51m3k9"
    b"lWM>9?XZdCZ%^BW?`VIuX?$q54&S#wD3G2_zMm^Uu{yw4<!10R`OxuSOTPD^3IBH|okOVb;k@yoChFQaF7f_5;v8rVLE`s-hI9Ch"
    b"@7re|`rRqg2kv(ti0Hb|&RL6y4#)f3dr1;!HTu>@*cvwU+vq@BpAm)z_Gfi0oGbW)eIc#4-<^H9I)k<wfK%x9J-){=!M}(UY#*^@"
    b"V*Rt`hr0`arAyU2hur^%ySJ_C9ZXic@vYNDs_#rcU_E?)13=%kzg3Ya@marPbr2QMX0;FN{sY3%#JULI1jb_71b?%Id>qH$xjTnW"
    b"u)cr``lrz%F08kWNwM(_>1xusnLIY}eTVyk;ti&BoEn&acyb7Tuzl)++L?6P@6Txd0FT^0km8*fUlZsY_KpVd->UVF5cvTb|Im5M"
    b"?Vk&nfW8_Z-kx=6uDX*Ca;^@k9fq$>-(gWh8-0eW@%`--@OSp14fJ&f&#+>n3-bj33H$>7@q3HvH<V4b|4w{4Z+`gPXx@BppWP7r"
    b"7cf;9lSyHUpd*Gak*tOYFwD_m<Kn3?fxQ-n153de_S&~kmyNTV?^xg+fZBfg&2`_^5WZXY-OXqB-PH$LfA9Mrk^QuvK79k|7r;uc"
    b"V9oTJgYQ5;Pj}M~ggab{I4=m=?K|UY`tG=WF*z&FFIu&B7kEM2`o6rV-nC(VFV5dvpPQG(4z|ApUH~}2r6%bQ(DA)GUk>|#zl(R5"
    b"eP{WI>-WwC{9XX6ZaTN^b*BO22maJXtin{crdKZT59qY<?zi6ecij(82l-E@SM8jgRU7Tw=7;&^5Rl&Z_Vyi;1%8eD)c^J@^DH3E"
    b"VoV}MJkAe}tKujSEA?ic8IEJ3z-%tkfdU!4&n*|LH8`8oy=HAw)3AfbmA#l?`3al=o;~}|kaUfakjT~)>t>#jTL`KzCbOsI6f+S~"
    b"wm!<5i%CeQ)?_+^KhnYiFWx4U=-i9Hnl7PZ=}}fIl~6x+z*VU<`nrZoleb?P%byfUMd5Y9sxDDL{1s|YXmJLqRQ{W7Ez(K{Xj6%<"
    b"^cV=FTtn5}Mx+~5U=H~_Vy?gaF|;yGI4-RhP7p;8mSYWO(w#tN9iv<>>5YUQo$|5(_uq?u-;Bq9FJi<oOr{iUL(6GijW`#`2>9`%"
    b"My0Rc^J@>nEn_W-fdcp|8;BDF+=vk&1)_G8qU7j0`bFz{CciS_B>MoR@=F8rs*rboK}(^-wnI@8OXYGwX%FN1rlL4PzfC;Y1N|Jc"
    b"u7FdsF1TYdNY!0)<EG68EEH=osf$x{Chsiaj4reS7*mJh1xOEYMFF>5&a>!(k>xlD=%ov!Z6eXt%Vp`sA-q78e7sb}5A&Ci9?S4N"
    b"tm2Dk8lg{mv|O2E3$K*NsqXRL7rzq(e`vpR_ka9-0aX6?MJi9DGlc`700r8}Q#?%vV+5wTDYdJ}Rm~?_{n9&|9192Q@fg!*+N-%C"
    b"-A=qD&VINg=<6Q2jO^sA2MIl;3KR&ILrEM6{2^igIe^H8lsg%YF@7Fm)mO7hN&)imV#$$LAQqOn?aG)_RA#c`7ko`mRGrnH$Q`Dx"
    b"@qIN_#hhEE%!^7U8-9v5EDVpm$!a#G;E^wnGA~Xt2ekvyuJ^nqo>NB($b4G{4Ty4OO7m5bC=HB@uY0^&isK+oz0S$vO2>XZ(Re+2"
    b"k5B&YPn@Y0myo$w&nbLEI=Hg$y{1q7P7a}yub2Qe<kh(}C^^!7+Qy_{8;JvCU*fAw31_2|w<wU{!X0rtF9(?zO-ZGM?TD#Wdj)1j"
    b"eFaU8LjLeJW=tAA@tiQ6^e8=gIxJ=6V<z9QWxfX?dt{K#633rlCLqG=Vm`a{(*dIafQ=tIuc1(w+{yv=gVqJX&B3E5ga&8F$C#Q3"
    b"=&6W?cJTT@L$^kz_d_6F^<EGPy{U@<hZC}yhM$w!--)FIuD>KHA|((qWe$9ydQDPXXLFckKUVgQ$jXXjJ($U+OWqSQA&hZ|AO}2Z"
    b"Lg^)ncDxX@7Hcy?00828zVOjh3P&QNeuOtGw0}@3Q{3j^0W7UUQ9at-RAo$LK}u~zZQV9STJ8)55L>Cn_b)@SMoE&vIoilMie^8A"
    b"3LBcMgfxuNDU%;5Km=1XZeW}9x{QwiF?>?xiG(gK3Z@y5KktXrgW6&GBsYA@#2fxmR5?INyznGAhZIdBOwpV<QG*@zgH#qTx{9WK"
    b"(e?fm7pUm!YbKk(np}Gc@IIkW5@1Cvrg+QLAj5%*%x18KLv1I6k)I&@@RDc(11TmjPti9!C}lMoIl-|`Vo~y=G9M&9YT-2a6TaYH"
    b"PpxK<CDAukWD~;7p=b`(|IdEWdL{?;LG)&o^yj@!znS}}9dHaE&Zcp|?wfREk%1L5nmaXIZL~5TooBzuY_r}a59MLB$<iwlK{*f$"
    b"d1+&eHL|$LKO@gkjA%PGS9Hywgj91F2!q@$a*j1JwWVQ^W!@aN%uJp`LZjHiJr?ujibm2Nq8cylPBlM)otFaU>g9V3G38nWK0I66"
    b"80Us_`Lt|KGl_Tvz&%?Z5nq{uE!!&(D>)1|5eyJSW63{*ZuF0(mwNl^tlet0Tl$%DKa%#y;BReG9MX~hmJ~bx#@~K;qQCvynm$K8"
    b"!`laZGk9#$Z>5_LjWc}J_)eND<7{fT&nLFgJhN}kCyz#ZYJWJNem35o*~a;Ff*SPUuc!`eKeo@Vd*-j$)md$HH9H<Q8t-l{Hiuun"
    b"eJl(cou|fyI-0ZgMfGK6QCQbdZPaUjc>DIu`S7;WxSJe*8n%|s*g5`Www52pF8phKXxz+ths90f)5}J&VSN1U^ZN#rtDHS{8lB^l"
    b"#mV`{nfquC8=qzirJL{7;l+=$tGAmkoo|=ju`@O{%P)^ti|Juy`K5ZZ*c_H#e(YUbcJ9WXAB%4n<DU6>^YYt88-G8(eLJyRRBnpp"
    b"zFc$(q}tf+98UtH=}a#xZMS)LcYgLb`G47avu<UPZBg)j|BA29%iek2cMFOQx5jyhphp2gK=F<{awsY&*sNs(`s-`Xzy??5K6M|e"
    b"9;!yJk@>9^5X`=f2ywaGdbTRA8&cxrdmvNq0kv|xlg%Qq0#Dn}@lc|tvET6nGC25F2_#Wc#I7(I?pDApH5DD~&hr&oLz5hc>cz^X"
    b"y@-z?fc!e(Z+*0jGY>+@Vi5*Wk?MLTEOpYkQxZ(1#CXh`?}t%8Q7LiuUQupECs2}Zq|2V8i&ybnL$fW~*ONF6$u`zOu|6%<1%TSn"
    b"_0A^USeMPw&T}QdGY&{-fv$?!@*lr-<)Utcy`Bbfd~5Mxa*(7%8!6N+s4^Z}H8k`j>~5Pc**dt#aAG?&Nw+ew3@-kXP0q5S_PQl$"
    b"BVKejAUMmu9NatY&4?we_pWB2@?y5VC9c-=*5_?+y5Ft9j%KZ79md@nnj5uwn-H<^R9%YtyL4yY^MZ8KWM`d(X^Y4`$hJu%_r5jj"
    b"<hBY&bS*u(xi?eGvRF0+YnVm1Th5u9aa>7WD$C@ylBL^VT0<i%_LlS_qF5GEYbiwpIXoRo(P?%Ua$UE~bGSB1l=)+igemCK_DWR~"
    b"TF$hwnQPu6_UN$H9E6}VYJto-jgy9sc`9x-G=;ji2Pm*$?*J8w)SK(y2ltZS9j%i{vUzfcQF}B6!KG!A$VTDXNnqT$Rv?kvT9Gw7"
    b"6ABR2yp@Q{hHSd7O@h^(E@(XpbRvG64qcG-igTrb>YNVq8(nCllY1$SoM^2y*-TtJ$W|M#W2&H&ojWuoH?z0>ModPBxKSQV-8@8_"
    b"bm3@WLFPC4TTxG@T0>)d`=gPqZU6!vb!OY%*Z6XDRl;dZ5P@zgLgxA;P$Ur8S6Z}9>o7TnWm`*bD_sJ=DT`Ap{qBa}$N4dAjT#-7"
    b"ZWnf3=O*wJtpv56wDHC@RDE;^N`n3q#*Gwy`!UB{^BgY2n*h<ly&bz{s-J?$UpC`WR;=31-RLML!{zL70RM_KZaAOr6-TO}NjsKK"
    b"B+x+;*yJ`-<)NdBiMdt3Ba+;vs;oJh=(^hh38Ztl;twXwSLE_4gnJBBiLEs!%4p`5c3UjOtqfsP2$t-34GkB}`LJdAd@=TMojP1J"
    b"@VByFtnjxntA4xwVhLe&p%}M&E<0gPgJs<Iwlm{)P)RB;ZA<ghDD=p9@RCYBrqu+L2l1U=BgwddZj2C&d3WdIKx%puUu*`WL!`vT"
    b"3|&>UiWzR%C2<MQrAeS}z6YUiO^_s0DPom)ce92@R~&QGoHivTTPE(r1U19dfM&Scdfca30eK|7o6mV;1^h#~s|*xF6?no)1(Grd"
    b"pSz*B?i*vTMQOCF>m~sPvtmKWZX}n5gf1piR|#&ewI@K?rUe>~1KH>Y7+`oJS!7m7Ds5`bBv_Z;^Eny9rAuTF$WjVRCE>Pi(5jW8"
    b"_Y)~PpPNFUmy7k;yIZR04wl~C4n^18b_T!^MrNXr)Ln<ya!++-;`JKgK7sHW9NKaW7F!sDX_Coc4tF{T1Mi1!_KIp1-ksho2b>&J"
    b"6`AI^7j~QG4Kdf1V-OePJVb$#KyMm1$pfx7iA%O7Rme;r5;3d{(yweP3RtK_p;oBpo5H1g+#rZ>Xa0z?9^BLZl0@7cLWrf&tAJ(z"
    b"g1}sFskEr(TjE+JvK^MLbkEly(AI<}TC><UJE=0s^Y$dz)X@Ma4(yd0(?ups)P8EI>GGr%7t!s@x3&s79t9&W`Fu8+stKrBDQ0AO"
    b"bX0Gh_%sTaMls?jy14u`cEQk~Hc-8;<J4nXL!jPRp)98tBRy|wK0Of$rf#>Z^~EaIQ*uF9T<O!r*EA8MJ(d$jxu5n9Bh4$+<LqWd"
    b"e4{Iur<l&+Imq&tM4W%r0_>3mJ~Al_ijRcsk@Mpbn?3RXJ!11Z)x0sAm&Ov#Q<gBV4<zhxo;>X(qdFQ|4B-(c?liiP<5>XNCqoO2"
    b"(`cI@Fwlvvtal@05`#a*l2uG|vW1X|^;xl0RuRA4#wtEHRb;eKlO~=GF5LL=8){EeSMyaNpslFUrq@1E%9Tp=$*2{HbXHnAZGxju"
    b"clI=DNw^t&E@O#EPC^T*t>VUO5c}e3+RWVfoi+jzwS1i%TJ<O(Lzv5*KmwWTP$^AGLbl2|CP_cugV9PNf&#8K%0)`dQdZnmTwHf;"
    b"37*@n0!Z&rstl{=vP(=Fi@xeLoMmTS$Tc)280v#MsZ+?uvta9`3l&b2j84L;O?LJ~EN*^Ut_!2+<%A&j3X~nObUDU2Zw=YCO@?2("
    b"QQmoC*wfM_DoUZQo33<E;gN`cPF>(s-E)=D>pA+l06%KPl2R-o#yPrKIQJ69gpYHwaMX@#h+eN7CfqtCV{3K>KT7)*ypIAZm>wQf"
    b"9+ArapHbOnRCZicJ3XC*wGLeRAkc1F*m}oRwrVpV3BSyV*VdJGJRxLSuc2u)VAzeKuM+A^Xra<%V=chDA&ib7RW+zrwwg+F-IfJa"
    b"pD+3>S-8o<KDY9Ha$D>D*=P@y@pgD!7dBIXm54?6!_uHu&VV|u7)>G4%KRp#bTSjw)S}P?l-uq?I-LA+yEXJMYA_eH3sC)(3x#BM"
    b"-13uAA};oXjQq6F<Z>BP=OoB{H~y%h`|CZKjauTq@5fDR%_Z}DXBUws)Q#JFZ=Mw(ph0)4wAXFD*D^EUYF!%oIa%6UzJ(otp9<><"
    b"b4^24uF>~~=772%)pbKgh89NsE~n*t1witGJwdL*aZD55+>^ED^rO~|o?1@AO?9%`IazafTQ>~#9(Cm~is>;iWLJ!7)|~QsZ?ri<"
    b"eHX4iY61H^ki)N-5{_}ji;y7cVw9f}+Mrx(<eXiZ@5dx-E?RoW(3JM*PAHTY?S6~)M!Q)e&$io9`v{=<ub4RJLgs~PehtmKXJ~QM"
    b"oNW_lIxFakf~=i$B&Q{~r~ocYMp_4I>M|KkJ>as0ie-?n;;D%OB)m4dVPDh%b4lb46?Y>mTi)<@4b2>6OQUr%I&b8X3l!3icuFlj"
    b"ZAi<_y*0>^wYM!sTIjmnLN@hvbXd`|HX{95PDyJJCbQ-CFw&Rqc)1Y;os0U7_QBR6k8SHMZUZWcV0oOS4p@q^m9C46!aK6-jac0k"
    b"Lc0LQ+>#sl{vdqsdr-)N*|f>FCuP~(_Ml`JQ%I-6NLP!oC-lB_G=3s~*ZZ5STuzB=>V%8;RI@Bv9{ji+6T4Vv%{DjfPA0y(vFJK#"
    b"+-D+`6T(Urh^^a&(}p-k6~VtX@81TyE`JX&H3~%4pj@vTw3n!=aT<@^11~G3n-k4h#Azg#c_3#6bQGP@t)EEu>|hY<4i%7ODpon)"
    b"5q0OB8jCSAhh&s)lTf2>F!PK+6-q~K(!KP-%~&ThQ#~XRG~IF&N<ZkJCL=UXxo2m50p0Hbsf(f4Q&n<ush5Px_emOi5ids_n^(`K"
    b"whtV+TtspvEcj-xHHiA7dW2R@%Qu1Ad>@fR=G;4Hi`b{}-3G!>ovBLfoei?)M?$D^S)kIRBBgF{xqan8b*t4l><8y!(QkI3)=v5x"
    b"+H3)r>mAXodYwiJ2}0nyxJ7+Xqp5+8rbHNNW@620M*u&Gb*ch);#^_TBC*45$C;#rZfIANP7QwtB@aaMh!j_D0?+FNP_3i$t{ysj"
    b"qkShKfFjhGi|(*&CpWLuzir4x#gv;iqM}Wk_a;P%whUcHKZ{rbH#09NMRTHB7b(pBVU|b1y=zWFtGNkNzrHkd%4Y%BhpG1Z22-bp"
    b"EK*vXnG)KkxLrao>5d_5VpBmHcRPY0Z{NvK<BQC==Y~OwNZ5Fe=BR<cRgLMFl8ycN?2d#^zit9usH>o?@CljdG?>e7=E_zHveh{j"
    b"F6EXJg5jdq%ioKZAEY)ExW--OV^S^}_dJitEfRcj9gS!(GS4$!jrw<$Sf>18X~B*Ro$yph8@C6stRR<CgS-stc6&}3y0W?Tu-Sl~"
    b"eP#LQ%a`V@?Bwhmp%?wqv}3HMcWc@qR8+B*x{Js2MDdIh`Kotoa*Whc?`WymErIPT^fbKorKVt)&@G!#43R$dpc<vFf9(&N-Re4<"
    b"ufDE3O`c@ne+-_adftbnQP)k$q*;77XPz=%kgtQ=R$YS_Cxd#ME(jEixB>}1YO}aE4R#;=ijxafWB1{@-<)hx&r}YXBzYC-bu<+<"
    b"Zi%SwO}kV)Tu+l!TQEu13RPmF!1|u&DHIyRR2dIR5(HnV%)>m>8<m!-kb)n9n|9nL-Fi4KO}j9ax^6PbMh3y^Q!<-0r*TjMD2;)l"
    b"mYR`5yGaWr^;fFr^Xix1kUiIhY80vpK~=JTph|<Rop3=w*nEfDf~}gLYn^mXWZm!k^zH(cE7{w)B<eS(1cJFru=`>l3v%yHu|aH@"
    b"yHO5dG+n!d1*DtO29iY2&Dt=}l?`6)`E3a-r_RkGgBTTJM<4-}7=a-XmskV$8^!jU^nFh9IuQIhNO4A>Q+IVw&mN%gTXIWlQtaXs"
    b"#RC!wMY7z!E2Uns(2PR==%lGm=fT9DbsT*uNLvCi#VGxfkS~={?+&53nwCV)nx~9X?Cz8T%4%qDA+>LnkwOlImJ%n|XTh9$0hsNX"
    b"Y{^=w*8)ABxOVcT-u;#oKqKe61GbWs;7ZbF=$a?tD^)WQ1mn{cv3CB%^jel9()$rfOB-@9Zse^0X+eKv7Oq@wW3bS19nI*FXK4`M"
    b"c_WfC!BrB?lA)TkXGW-wg5Xxl-;#YIsU4}%qz45l6h0Ft3aZ;BqopI@_0T0v?w+;5$iecUeh96O9oF5GK!jcgBLLwNG3#Y~ps)(Z"
    b"1+y3vS@0c-7IwqmV37eS&kjWL?!+B?$c_CKltQQ*+1yVJe?ADjtpa6<6pTOo=F5>&Lbk~nEp53~#E4v>U!g8>GN>+P`I{VsAxDNm"
    b"k7QufB^qtGRj#pX`4@i~2cxVJgq1Nvur5_~;5+_u5!8E6C75`QFj772zC7Z5!4w)02e?b*gK|&$A@c`|bj6Jq^bV*axNrLo^CR7N"
    b"QjfW0)~N&-B$Ai)QkYlw8=siYLm=P@GpjpL(e<P?*U7jk*X$T-)_`UlqQMyjIU{Dz*O(xAUqjL?1-ZUt9k5KdDdie7mrqMGgb_!e"
    b"+3wSe>fL$udYEi!Qy~jK&yb6RMAS1zD%4S5g%K#jlex5@b|Bfrry|kh2wDiw=0ws2K~5VW=zw<E@=;ntV}S*Yg3z>FGstrJ=7AS0"
    b"#Wa!8sNI2j@s$o(kSdp2JIjd_jxaxIlpG%Z<1Sp|B<$`a*NdvbB<ODxnvohBvmh(_WvP8=k!FX8u$3pt(hsg=Zw}0;xAclGxS(WU"
    b">6}ZX8yOA^KkE~sDoNn_N3iFlAGD!A(o+)nwg<{Pe&}Wi#ymP1m%`>6Nj8D9F;GAdyjP+i8Y*o#b12n7)~?247+4xdrrzj)QkZt^"
    b"y{RO*ym?5$m6?m1{B@_)mxeIQ)l=J{p4tYD3rk^xfl7jiUGFvN=;X81<wMw2=<B*P`i6v`WrXFUpOyww3|GDOmBu;nlwC3SQW$7y"
    b"C;{jTCIjk@E08D1l3L?fp`O=JlhHSj0_DcWHO%UH5^8n7!R#k1bOF?S<%(yXq$hWqB2l&Bq2ewpri3I52J%>OvrFA~_WbUy{&%zI"
    b"usdVfaqvjgB$)d&CMp9(7E-S%Uk_ET_m^vT^cEPs9_|l8!u;p;dW3FD*M0IS)0ZH%#`?b$B!Wai8jVF&hKxSSlNy>nX{-*1VC)S{"
    b"l4KPZPiibgWi;Zz(~mP~&Y=w16=b0pLU+%b&}xZuxx7L5b{HdS9ILn93OWNxrBGAXP2e)Vm(b^Lu_L~%npQF8$+tb_q2yaG0|^^H"
    b"xr|hcpN5bQI97hlEecgA#WG_FA(mR2T^YNoZv4iqq?L~9x?$?4SFURkuoMZ$$$_SdyO4|%B<>0Bp?PO-=1e_TUT&)-p<-DvBee9!"
    b"N)yTrj!3ymupEJWVg^u~!u=YW5PCw-Rj@Kqh#aaNNb#QM5-XUhqli@~l4qKb2ZEHuEk5BV&}v~-DW%EyOTlsk&7<K@WN*&OlZ4s|"
    b"%$q77wE%kcI87#j2z@`xiUsjRJF>$LCWkdq4v}iZSY_iCQ6eBE3=m}C(z!-sL{W`FuNj~SS=g<IP6FN8i~|(aErU#WM3ExMkf?`9"
    b"QxOFl2ha*43fHBOm<vSlg(#|VLL=lN$cV>MTs=Z39&%CLN=R@<6dvvvE)a#%LBYY8362S5tWakWKK%>1m7)3+A@}nXt4^0W2fJR6"
    b"X|67wT2%#~YB?6H)ahWI2HhH15G%h~fh!(yg}1-3n9;{j>{jKy@rZ%)RTwq}a0Yh&bofI|>ow@Q@%Ccr<=qWwEgnq5Tn{Q877Zv^"
    b"W`j0GUh(M3-4vTIW$my0<rI3{#HUY7^v1n<_H6i?<hjtU`pVcdprg)+jT^no#r{!;QBPTxI=E(=ng!^<RqnDKhy+)B@iT&BKkcu5"
    b"(vREZ>kE>|X<2q4U&+C}UO*W!E^W(YZ(VMJ)v>2pu2>A(Wj~{tux{I}(Kan4(Uazo`#C7<TZcr9_hhLxNibd7lYF0W^L^iQ^zz#G"
    b"m%VtT#VgY*!n&nJ!nFliP$lzC``mXG1U<Std|D8bz9OzdM+=Bm6ARindAn=)T}bTemE-tL5Zm5rROU?~^xTQ9v>_UZyJl9b>p~-2"
    b"T%sQ4vzeo&A+LI0U*UWL;WL^Z7raFLL9Ryyl)z57my(H}a?9b@ab>x!JoiwC)x2bUQS(fgs+&=(ZFtJ&CVkc2lLmoy+blH9etn2Z"
    b"m`}Q<ou}@j8V#n9@}Nq`g-6yhEg+mWzgdyABo-!z?g8sFXgaWKYkVJPC9AFZdQ6+)CE|IJt=NUqD6sKsY;i?OOV3}j*N?zo)>-pz"
    b"wFN>n+MFy}QQuF6#r$+1LjhuGVnVvbVK+?OF)cwSm|VKhtbArqLWPlTL*I|R<yLG!hivmUR63#%6D@Z9jvGi&7f%T_^j5_AA_RXa"
    b"UiqCUs9LFxHr(O7AgBUP1G&;ZvL_UzQQ77w$R3IyJuI=1U1Mjw?qG5#mQ%PstvUd>ZZ%i6>wCN&;PpXs2{m|*tLY^tH1f{~O$*|u"
    b"lUN^N7L=OtAzPYIMCn3jxNjbERuj`(4=a}|KR4Al+MC$M8WkzC49oXuq?d(cZaVsw>C8o)N%cj@mJQyGY9`I7z$qTlFt_spSXigW"
    b"DJI6c1e*}NKH^VRpF=NDW{49Erv`*gg5#bDF)kvFUIQv!s;VEgfPB3lZJu`(&s#N%g=nWUpq5U)uY%baJS@%5+F?jMv_yHt%`62P"
    b";SSE1`z77D`(xAdC5kn-+@p!pOxnUaub~kQRkaY5)*PYHQaNOx?oik|6$%Fg!9d>oE!GJjSNE!Wa~W6tTh%BM|2WfFgQ&CwyIu<%"
    b"#U<{kX-nuCz3DnS-J#z%A~ecoYGOBblFL~P(P6B#$~^_Yy0$?VDM8~!l=8J*;4<rygW8*j1(YGsTpkMfW5?q#(sSZM=NoIrVTzWN"
    b"xS2n8ho(Y;kS(-q`&ZT~8R(i$Q(-#vD_xaCRTUQ#bH+i_F2s5~UPve2=gDUH5d}_AcNuE6kwu(6E!sIoW{=M$%4xD9%yc4*LR!#m"
    b"x(cL?yWZ~l>xP5@$qh>z^NiMPC)r%37iW@R3+gRQVnCj%`;CH?4DPOm>U|-43KT~Nmpqq;)cW#}<q}*TO4_|-ldhV{w&}1_LYAvZ"
    b"36vpd{7?WxMI>MQX5(WWx)rDmiuG6H*-<A1)Vl7FhjCJP1Q)wvG-@bt!B|UXQCC4~UhhFTL-QC30!!q36zGCTShd!xPPt*T0v4;u"
    b"(?Inac@{MWxbz)~iPWC83<;CNzBLlhC8RP4OtfKcHzXe00tlLxGU-kg+$w^M9T#{!Yoz3OD4@<wBi0RSs}M=H-&eo5&o^kCW5{D|"
    b"v3ZbCt&%qCp9^8>$(E8P#*7YEIwbVSEu0)c`pc0!TFov|QM^&$0%i?O`{rCaBf@(v`<NDAk=ts?qv*V)Mmz|D`JKkDG{vn|ZpkS^"
    b"s1q63OUB)NC6a^gw9~>MJH_&s_jTWm#N*7|%FtLUg7LA7n-)+k8Gf>f8}hO5m(|`_u8Ol0<IcFrZTZqndSdsz4emM95-e|=#L^iB"
    b"XQpz*XFC3d{N>NenCz@kT{mEi@pI}R2s^vZRz~V(w`!{3H0KGoQpjwtC*3vE0kp-81OUlMgED38J+@d6PV7Ku!4A>X(Ci<_M6AMB"
    b"iOvNEo<wPb0bplvv^1B@(phS0-eIqL3tQt|^N2AoUFBDINc(3l9^simdUNk|4St15f?G`#=*a6UP~UMYDkMKm7GKc>a{Fm+mcis6"
    b"HUsI@T<^&y*H8Q+B)dF^M67oG(X>;TSJ$Khbs<8RWdD<-^zh9{s-gLyPNgke5HYK>96rs6#!w&T14Qke1L;+caHLp{c1=0fQ-~T`"
    b"DI5SLWK&_SZ+7Yq=Y7Pq`LGP0kIF^7%J-zdoc0>(PME~3>!ODXlzg$(UG(i@g`4&ZeUn<c3S~*!Uk#$k3`qqpu5A68k*w28eeoVk"
    b"L2i8&CW~}d1ndmc24Y%S+>h7pm-Ylf5BE0+n|^;CKtN28k(S3;_<}$uBFVHbpC(g5NM`kp0H+EO6AWMHYHnJS)Ya3J31I4}AoH@0"
    b"N~QZ0{3`#7$iE>a|0vZbs`u?ojtPBGH`BH?>MU(6dmL0O!RnUo?4wxBmNVg?E5%Z855L&St+XsvC=F#i6rd~FfcCzoTg5)sxp~WS"
    b"sVPA`c5Rgw5<Y55%0x;V&_N4@-Zcg!j}@;2)uk8A{nVW}w}rS3NF=>=(|dCx(`60KRGA)IomAc{YkC&&VCxE~THngJnd3<nn}^D!"
    b"WlhE6z*gJMldIhfTzQJ9r{z1sMU(!eIz$!_K|38+u?yK4^HU9tAG-ux3{O97_<ONEnsL9#$juv=N`QGpRl!vk3OSduQZ54`FYyDy"
    b"-Q0&PiM2GRY9q)mpbIa_R$~up2-2V7mlo6wI(5ms*as7(y=cj7kC|@8ejtqw0rj9ZhV01OfvVXYv{LdQ%n+56=eWPw^}At@lU?64"
    b"WyqfQ4mc=v$4it7E?Lxda~n$L39_QeYH3`xpq+{Pl{)zj%Z%wH-^CDCQ!l1Tf3@qioSEnrKJ7#G3`G+8c68{lWquq}!pCsmnsnS0"
    b"%b1ViwoqiRSYM;EnbRG*=2R!Ht#=xot>y&U9Q=xp5X4&V?JTe3&JaXc7DNua>q}IA=Tu|QP4T%Do>Llug3r~1%^X22_W&a9xQ5I("
    b"VrB+BhajeH0^Sa7>^*G+61#p|U(91HdtNL><sSMTK*2%xb{I`5prBWL{!h+8^%!+&qrn7m!lQ0qb11`Oo$MU*Sl|X0cGgW?EfnXI"
    b"#c>8j*YVP4^ShG?JGqjG)4X@dHwho@dSIdCB7W#*KA##ww~cCrscLWI%y`Hrn@dcL&h2r1lEd}MxsZ>u2uNCWx7%-|dLr|a>BZ=@"
    b"9`izce)^nOU%7=xk|DOa@Q4eK2wIz5@|^S?wby}0an;`@8VYE|k%ZqXMZCY>EnO%ef*(i&BKUt+;2y7L`bRxpvU45_48?R9>omcJ"
    b"C3Z*W?UHrredxlY*mQ%Lp~>HFIsUF+AGpE7AXcy;`7+kzo}<O1n85Ee2tIc2SB+xWfw~)-L|V8Fjuz4AxRO10-It&~KUs}MlE<D0"
    b"NgpzDgCCjt=om+C$A<D#V+EaamaiwLF@q2kdNVsri>g_zcN;zVx+CUP3nu<@9gliFa@`rBI)oznG-yl@IhcyybK&|ZODATMFZo6k"
    b";5m5c*4IK(krEPa%F$ILnKmN+;5b7nlKNU*Ax}!qn`rdC^5OJ)(lu+ED&t0i&L4wY6B1E})4_xwXifB1`8WYMbEz~wNFF<RA?UpW"
    b"cJ)vK9o2f(6cyJtHA1+hx8-jT2n3~r(vYHT)iw*4U>xj1G#6T1zPYm%h=W&wHcODgTBLinXw!EZ?zP#*Gjthk8e^|v>QTe5ZwwHv"
    b"nKT>SZrU>SUDR(ByCyK+mA#uwM<+?WKMyxS;+cS8J2(88L$BR`9AGm>G2=e376b}%X%up2aV?Z){kZ*8rfYGNUvJiq5>Th!kO&rJ"
    b"OP=k=#qL4B)R!}Y>7iFpS8b^Id=jeO(NW9Tg6?Cw?-is_6L6Y7`KSRe4R_RxzKUdM=!*v9LJ%Uoe`%6!BM$K_oJsWUwpbUvF1hy7"
    b"T{91s+wNuET0l!JvJ<m(D<=_21WUyevN5#e^txz%tT|Y?2?h1Jyj7D$V}@_lFfA=6&OJTN2s^iH;)#mBzr03N5ds)nQbwfvGR8A;"
    b"7F4pMHki*n#4~Tr`Hc)69a@Nbk`bFRHZmbA7Yk=AH>VAueV3aWzAy*O;n3ic+e#(uD1EUt1`6nAQC7$BB(}^ELFTrp1+EQT;HO>s"
    b"K#FF4ta1BepYlYCiY=6jj*eZ&;EIQ314;~Q55~4NE(&nvLJnKudqZTCQ%J<Qs%2QYi_7h1v!C=MMymOEUJy3*b0SU2+7LXKOBA+4"
    b"1ysv@qTvdpmK9?{Q{2dz`{YPS)RONsg_`i%^+`c!)ac1{xV*#jzPgFP_-&cHTiP-KQb1Sru#D$;O>D0u*~}CQHQ)r)_{F)BT!I>f"
    b"j-fT#$AenTn6t)G$8)=Sv+H++n1C6qo9rYXa7CM<QY;GEvcJS6`6vLAg$Pth<T$!hJf!|bP}VXCZ0q7t#<K;9XQAO~WX`1ss+-&#"
    b"ilk9I8u`ATvHNCIP>Oj132I(H%$XRzn8ZqQi*yi}?iI}9`cXg8Dp1DOv=yM5ti^8#FbZMgtO4EN4!MHz^a8r=eB=BUExhfXL@Vqt"
    b">n6YsF5BD9cVqxpA>BD7PmbHoAR2%G2-O^=Ob#ee0zpw@#@oF3c@fhLkEM>8Zv9RYfpJe-jTx>@KuPo!)OC~LV$05Q&&j5p60|6w"
    b"lKBmk_{!MGnlRQJi<TfD(ItuyDPXK~F&)UJppa8B4qVyN@&p7dE(vG`tQs4fb-f1MSc@-|C2auJmm`yH){LNKb`%OO)+yoy1t6i?"
    b"8#@%R8wqYD&>Oq&E}HVX)4_3i?W;`)P}51{^VEw$)a`s2oa{FEiRpwU9zTty(~~gCiQ(jwoh%Os)17JIyMLgShVWVV9=2r)0kzvr"
    b"KDoK5Tg`(?7TR=j7TkLF1kg%p#J*U>N>o;6&>!`gOD4CF66&bn+1sIo-oGu0!**<C^8n03y+~%zWw4X65i^rM=&BFSV7eds-4NvQ"
    b"XuL{@u^l=LlvjB>-Fiu&CATF;gB@`d)CF5!Z#G5;@me4%nD3W_twoSK9eE5@FS7Ot7<YXIMQt_+7ogpro>V+gYbxZE;pKrE{HAc_"
    b"J-%>@+-48d8beKR{>qN&3O_WZz<uEIbIrkn@}R?HJ!}JL1q23p1GkevR;`BHZgQx0BPtS2qTm-dx&;R|z-)9teJJn)11_Es9k!cC"
    b"XG{{!=MsZP{KuZEw1t?ZNWPGm5YxsKDp>7+#tf(+OClF1uvlEJY9zM-C6Tqmoep{o0dy>ZUupDKh10CL-ZVST6e}LS_&CoS@x7g)"
    b"IWFA{e6cZXWF2t1*@#W0ARzpRBTbnFp|L_Bfrf=xIYjF10L(&Z#=7EI7HvjoMhS3@W)!BbQjck26yh%AT1>5w!mZH7v9uOf)`YIv"
    b"ql!=%kfyA?3#m^})*Mj12LZjPh87xAAt(j%&tyqXcc=-#o@!{$_~}dVYur2id=$c;IpS%NZZ}EbWX(Vat|jVr!LP9F*pwAl6k=fD"
    b"X3fF0(v8AM%S5AIr;&*z(ejb1N<o*8qjm~G{uQ&JUqvc0D`w3J2A(nXHooX#)+EpsqVYoNJHhkfcLv6-=Nwq9@!>ZXo}~t36(Hdz"
    b"Fdt)*$|AGkL(-*LF(<Tzkr>bY5<Mz6EdZtQ8S!UHL^05ak(J|%-poG6#Ly)hD-!^9J=mNT(!m#zIkrYuEVb1WG*}$&rnuQFK?|4^"
    b"==vMXB0(+_!p41w%*;$^^OhAMGn3E#hwWhavX}vFl841$;K80rL<=jF63Pe<%JVAsL-D(sg7J<~m*^+V8IF&@bViphKR(;zG>dkp"
    b"C7UOVQQ#Lo1oeO!?>Z|m5<9q<>5Fa*^_!q}7%1s(+k~8iF^4fxB`j;6+59Sjv(Na{(6C%S{zIT)G0w;p$+*cBWPRZtfkxnn${nnY"
    b">#}?Uq%A0MG4KrhBsCz=tSE6tl5j2RyO6Zw5v%Z~NEOz^$S@i&nV|7*exSBkq<-jfK;s*e0=dm8%wJJR_!Po5R7l`MR=rfmvVvY*"
    b"5Wu44YPQ2CP$QEFjGHJBh%^yD8Yw)&;lcr9CG7s9z<2hcg;hy{nF%J1q_Q|9rLG%d?GjhtPRO*2##tUmtr;h8lVs6VI@3L>T?`aF"
    b"{e>}1ciG_$bDI+UwAj=ohYwT%>ZT2~0-mF<8}#iCg=*dI1EAcxJcE9MvUV|C0x8LqLsANe<RYfNE2|wSeqO5tvq&#--5EYU4HGPy"
    b"fQnXrA+cz{WWBN@x;DY$8X`+wKS|kG2jSuUOjjTk*R2WIv+6NTCGyryCSA~tj$dk-X7bjv<vwP?&B9X85FIFhjf8odkda=+u$WlF"
    b"Wbd+aUSa}b7MoU0hy;bLQAl-5!z>97=#$bSLV3`dJN6n<*~8Za_9N^BRJLB~0jkoU5C<anRk+jTj69kY9gIsZ3tXy=r&SXpZMThe"
    b"quxf9iT(hMA87<oi(O^B)o0&M#X83_1Zr%MJ)(wiYK(xi<~Fg{4NI6#E3Oz9P!cX$%@RLb_rVQ*P6`B;W9~-Xl)!M**-o)PDY5GU"
    b"fk3&gH@A+;a}{c)n}@)dKnp=*0)24JxEeV1b%9P(U=5s5x(G_ceTCeL9|CcZ3v37*sH-NPBwwGl0|TSO+ygU63e+9caf;xgfT7wP"
    b";GQZT_V}pNBrECTCtp*1^p1~S1b2v$7GhMK;C?m)qV^Ih7F;GT#@3;aesX;DL-_FtLfRmS%KJ5&!&MGieE1EkyDD$KCrzwqz?g9-"
    b"3yoDn)I&<xR(raoaFGR`vBQktP!yR!OH2d{qNaf#IaZhy3}^2_U02`i6apFv&?`_B5ZQi#nhinPSF-=}pMY}{ms7`{M5p7Rv<$^m"
    b"i6TzC(3}QY9)wEh;9FelLQ_H^*2LRV?kASd&xR7YjRJuLx|zpqE3wA(8gIyr!FNt1Q+Pk*a>tg065sBKZ^I@Ka}#{qB(#%FeA$Dv"
    b"=kEQe?w&qx`z}w%J~uOc)z;k5E$vP9!qnP5X&eX%u&JCUqPO6|)9K2D-x8V|dod&Z!7_~N8*0Qgh+V*ZImXvdvay;d#HA3d6f%Q9"
    b"hz7;7ODr4@aV!-$KK<F)!m%9T^U2535abih!gq^q;a2fEmI#i$A7gf3EnnmLkNYl;M`>2q4b-qRApTneW(MURrk-ZSV@%TB$N1;{"
    b"5gW&!_lY}mtMNy^N#PcCb+|Q8IZAYQ36Jh@oZ#4*sl=5x9)6TqK~OlRD{x2>gF_OGXfE^=FyB@olgf~eT`C2i{Y`+kRO+E@CvfYc"
    b"8WglJhN&BzdSzn|#u66**Rl!%u~Hbz7LGZ*Pf8zk7Zi{Ck8vFh+|tzyay^AxG8Y1sRK*6d6T<i_1XNupb%2x!pteGo@2kL-WJUmL"
    b"x<}9$=;#3iEEg$^MFR!8`AE{P+{atQNRSGAzlgFS`0iXB-wXhqt>M0cW4eJciSfRPV~LFm96LCMpaJs@98X~Uu{wxTserdOIMu|l"
    b"binZm$3q6{IQq&ObH8^41A>0KGaH?=hU53lQN}fNzjq#OxW?V@o<}>bG4lmF%96N-Mxzj#Z4%#T8BNdW>f&QiQmU8j{&2eFJ^ty8"
    b"?-}T?#SH!E<9rqV6gzbLxt1Q-OPA&MbA#%aA(H}CZLnLG9~Jnf4Ey;SWh|$3GHoXKQr(E&5;7uYB!8lD8Fi1BHXC?~YMT@*+2Ecp"
    b"&82HXVj4&69rlU#h41wp<12L;Ps)QcAVbbtb@X*K_@;UY>uSfq(4;}7N92OENP&DI5z13aitQ`6I(kBejEgT80VC?W#33@{n34V&"
    b"1rUbeCdu8AJ;B<#)eH48@K#(@N=cL+Ap$YoPc959LDsQubuQ2+ko0;1)jd$gh0pAN{mBKsOFK!eZP5DULT6lrY)(YY0=S^riwpLz"
    b"@$t?NMKOR1TD-Nsb;*^GrMH|TO5mb{x)>#&Trk3A<>tr~B#=Dc9<CZhGn6vH_i+n#q0JAFn5psR;`wTBMRCBQfD3#PdS#HrN=TIW"
    b"8NNGRPS7HJ2>Nd>DtlG{0&n?d9S!QjS012&iw$+YaJoZOn@AY|esLjHVoxPWwgj8$f?96E%o8`g3<ci?jSBQnWZ;r|Q}~06L@`{~"
    b"x*L^2E2UKV1#aCX{ujPL8@R9_DgfY5E+C*wl5(^CneZh2r+coE3p>Pz9HQ)z3(fuH0`sZ61p(@BEvh2005g>qQxy~tc#@AapQL{n"
    b"G~<F9ku9TJTCJx=LEC>IQ!<^P)9NuD6%ZAqmo6kyR2qXH6rf<;qlYPh=V>3I6a3<Y4?(#Htb;kcbWsHsf?msX@#X?T38-J~s}W&k"
    b"4Dk)fhNSUQK=n-=)(@dQVifm!)jOHHBuo|@uANy5g^Fzhprr>FM#TUdx2-J|@aqDm_ZZtmrnL#ZC^)CS=>?@PN;pEnR4*x)-+mEs"
    b"6?(e1?+gKGO^vi0-i8j_XK5-y6Hpjl>#YDVgBqF@3gjV+1OxK42-%y)odVzR)r9!)gA4W#2X1+MOL4(mdY)D;ExQJD>H6WC1afy}"
    b"QA))HMp~s)2_t!YVF)zMMEz26F9!%E$B5_&UDD*Ki|9!wGo$!{{8Kj)M}`TR9HtYdIu76Bz5>A7)1n^VvV#A#(4r93lvx!_xey9w"
    b"lsvd7um*i9-~$bdKM!5F0*kcwM^tDKst~nM`Gd^3_=Xsekj4)#Ub<MxP`4*f#y;J1Po_*4a)R&H-vEJ6E{qx%ynUa&bwQ^t%%tGb"
    b"jEmScv4tX|;-vufhtPiNg2gwc3yib`d(e`686+%d!n!a<YW&uPAGhKce&TV&1oun)2!PbN(G|%fz>|U?AG&y36#I%1drKa=0Kj}A"
    b"p)Qc<B_w>%3|w@d&QLMS6cE>6Wd-f_+V(3_AReh4fzGm5fX~YpaxM_};mL(e9^aXOx`6N+tNmwSf@>g1P(Y0Oas;Uj-PT9%nLN3$"
    b"Sd6S{kJ5q&y^`bBGuKe0k1h$KG!rKwlmqodf5JtT>M&RRjL;Bl3utmwTtg=E0lH9X;*w+W^zJ9c7?=#SMn*<;IUp1g_6|`>2c<#C"
    b"4iY#Eub*fh*6Y6f0x6lZq4ePwTH-$a;$cyS`E~}Sz{oJY2TZAut?M<kj=JD6%FvveE{5<Ee*ZzGi|pkWmJjBj<!dkp1|=bJjJnvN"
    b"z_dWgF>XtRiv0~!z|X3)c<3TQmGTTG1;4x}3iyR90hF0L4hTFq1OZiC6oZ;Bkc+1!Vj-YA#DlsoF+R{#Tmbi{w?!Rlx?o8HD$$A_"
    b"Jivsyh*`m4C>BvJ=x5{^USA5J^^zmOS_^gT1ScZNq9`qnM3VZIg-OcmzAW6}x6(*QC3sfqFr@T=P0I@V8Dp$NC*k6FkK@6Q{zl^P"
    b"R)M#y8%&iW9CvUGNirdviwP9J!b4*JK7KUly<J>~XW>g>|2}>q=*?+aetc4iEgl%s)Ak>rl_zLy6+S@+u~&hnKS4uWEh=~l`}Yri"
    b"gR3!uu1d)tK;u#`rQ1RP`4Nn<FVO4@YZQ4TCkB4;1c~0H;+IZ9EmPlHb4ZFnDfs~!dX@)h`6p;<ZQKg9@e{Q2gomWoH@zO9`wX=2"
    b"9yFz5=`E1!Obc7XR#-%Bbse?D%ThP53$4uKt+}>TF<tJ;^<om9iIiTJlkx-=CmHN!r~2Z3OXUU$brv^znom04L<%!Q<0lB;oCX(j"
    b"EZml3%46LE<J@G?fzsvFyBg?JQh3MfkNe3&%P+HO6;SKvt0rzTt7_;Rz!mdpnlE&mMwLaYle78CES*ovd?t|t%s*D7c=@cTk>cVh"
    b"Dm$M+rXp(S2botd2ScbdMp}4|b+0o@0F{48Or)lgW**-VJ(oY~N%&jHhg*}Mb7|L*LVmajF4jIYR>^Zd6#zB+y1Duxi`Nfs0^7=v"
    b"o1LPmeK54}7VpFxaOE#2_I5UfN=@lp4VYtSb{g+M3R=hwA($`rvlN7t89IgQ>N&m%#BHhdgSJsCJT0`4#YkNB^8oZ>qH<NB;UDX3"
    b"MPhCFu^U1<elGK&4sOC_$he?kta<5D3z7)HKVkm#8zsLicPf~Go6IMCI%@^^=$lF{&7+BzLpmViNv9P}%HvF;hna39E^o^9=VzMA"
    b"MPn)lnf22>y<M5ctt46Q!rOcjC9|D+TvUEC3iwCks#YkYsdrrL;tHJ0%x1Hidd$-5x&!^z+o-sBGK@l?8dNX^FbrseWZ6=WOQ{k}"
    b"$VixV!07jeR_PC1@-&;M_t}`<KzCd;H9^>PJezvA)g-U$20-%<xsq^7k=lH8BjqT}PKIoVekFTtJ~hvP_BI<o=U4h9N_ho=B8QjZ"
    b"Mj*`Cb^Ekvd-cV8Lu1qO8R}w6ukqe(8nPlz#!T(bhu@%?R4clOS_Z$`A$p?l$GF7<YWpyhkTc-MrS-*ol)WL*-SQ?RFISr=%q-?p"
    b"Q0dgXE!su`J_6KJd(rZ8FkBQ;zLZ(|Bf&1*#k=r62NWm`2PFVLRYUXPUP^KeH}t-mbhe<Mi}P@~p&#;w6rAlTvp{3WM@h6(xAQh|"
    b"zq1cGZ!C!uLsPe)<JQbSuyI{zx_4b_>ItWUK(4c0e!^+Y0`s^_-kzR94oduqdIO!^;s3(g2B;g*OL&Hm$w4fHFdK9+k|TF@O9OQe"
    b"{irg=DH!#nb6-xu+S(>Jo49Y(V|s!xn=uY6q1{=q8HYUk?k$Nr{*C&Rpd%9`!FTJ2`k<7!*<+G`=ilN-WF>yTNsImnXrcrX_E@6F"
    b"#U6M=cZJ&^*pG404mZOIauwiW|9z<&7`W=Xi8eeYfE<L7#BJ{p!;CWv=wosR<K)o$>!57u4eI@T@Q3H?elsSmPf+%Cp@-+ihLq3i"
    b"&qpDpot6{+@+OHqQEeBkl3z@O#JW95_{=vyKy&{dbntIM+nYD&u_PpM3!*e+*SZPpRBq-nW4;)=bz$Q%1wT-?%y?@C{upnfiT#aH"
    b"I%*{^&~S~LPiHI*h8sZD&OZ}DnJ<#+R^1mWs-w%x7oMbOCfu*0b#=c!wo`~CCl>c~dZ?oTZzj0!THt#CEmjjlI33M)5%KnrH>ybO"
    b"LxO;i3VtH9g^0TaiQH{t>I*MRW{H$vvcROC7LRca%@XszBJO4za+vL{WHcrndv`Wgn<_F|d;Gq-bO-(=8qjHDavnU&j&Q3GH;isX"
    b"F;6H+yz1^sepcPrKXel^p%KOIL=)i|qcRAGkluh&O(ByBW<#-!E%aQ=AG%b|UfVokAyo<3gKCJnVaAa$=xshd){k0&n^i6c`2=*Z"
    b"jV4uos-_+;hIC5UJqf>Q&E~<{t_v4mP9YY+#dWDyV}BZ+;CT=%z`)ek5<apg8t2}-F-w_<7mzK#)T%Gp^jiozRiGM52CAvMD9G11"
    b"m!r(S*|N(GT&jdw27w8p_5|uT+3kY=)Jt_YG*Inb2of&-ZTZ=)>Mg7FnxFm6>;7ZxfnXt796>{+y*+fQ{Itv=oYoum`NT?W`EVz="
    b"5VB`W*2$txfiv!c7WG^LH$X@rlrtvm*IK9q#;=2b#`uk$25<j({<B+iAR3>UPL%XGgVN*a#g*$)7mWVC)KaW0(Sj_DVQ7H^@R?|n"
    b"{o7Ohk0g$9@P?bUKE_Gk7K{hCz~b}%eFYWm0(^9aRqX?Zt-o+oN@UNQ0t7qmV`(F~vzGV`s<tNjAh(@7?{jZbLg9r9_w+0FAE?0M"
    b"6}}$GW?IfOtAvyn@06r+3J3#|Aou|m$Eo3gBMf;eSH4J!;Wo6#`T<PLRzfvm%Td-?Xg}twIDhb?OP7s{9q{1lAdrbFJV2F}^1K#i"
    b"aP4k!&vAYMtDSh9l2i+4Zeb~e6*ytGq=p>d9*d$M@3O?Oq<BHNVT+cPL#i`1c!LoDOv?hd4tSDO3)Dv2N~jF?Au-WBf~>HdR0}FD"
    b"WQ!SOlOe~~Px4`t<Y%D|zKEsb5mX<H1FV`JV|6C8H4)X!BdDxEk7Y&5V|*u-gUA_Q7qX$`_0OrIK%PPyGp?wKg0uWtC4VJ+$)Cvi"
    b"r%sqzoRS!8kqy@Xb10Tm_hoT)pS(RHx5PEr^eSDNi(L+WrJf9!9_t~Kh&v5AtO22#-F`&;XJ@FW69^%*A-BB$$jt1~8%A;?nT$o9"
    b"mGf0FOCYk}4K=%ZRRwFgc+?>)5)1*eiO5j+ysbd?@I9<Opfy-dEoc$)dn^e*yNy6gS=m3=L~h;+AF?hjEXJ^UU9@Hp<%0w|#eUFI"
    b"TadY-#uIl~OdHT(jzCXwE5za<Ut+}BE${dpqMvB`V@!uo^HtN_3x4hB1C_ecS<Rjx7{~w#g2kVaGHXLI@N6O27pzuaa|-=%dwCg7"
    b"?fL<ZXToM&wU=ouVWTqRhLERbt&{_AzAkoss1e1C<uDb>%rQ?r1%v}l&*IUI;39ybdQnAcSp3ut++MWfBvfavp`@;_6t@+5W?n17"
    b"&Kqit6LJz{%c`kXX8b}ck}$Vter6@nJ};t2nd)ibF2cMf(fSICr|>5DhFNWKLOr3W8KQ-VaGw`c0%2yesgYoj23<$xg3$Xy>wJS!"
    b"214udu+)SL<U~lf9aeTSGg9r-N4J6Xn+ef)$;~S+`~^@x*Yi!h!_FIOLTJ5$Rsj_f55}BcSr5g=z$KttK$c*F2hacy8`J$__Ypc5"
    b"d-nx;spmyiijY2(^)d(y{Deyw$d_3_4%5jMH#k9$XmQ&|&MSs@7eBPZ+%@{#8^RbhANSe9e`UPZV;_QC*=qb7RL9=Z<M3WB%Rc7@"
    b"ntF%Y;}GwIx0yWhSAB0tqG$B%cfR=;b3exXk8$fy?(bL%hM@E5H?Iv!11ZBmf<awP9@J5TnTe7I4>Ng;Qzh5{NKIwV0P)ZskLe`H"
    b"jbyef)7hucAh2AbNqL2Coz>xnQo3G3DX0}%vN#ENPp+<kg-tr3UJ;67yR+C?Nx1h8kTt94ut)=Q0BhR<X_KGz`3*`B?7UkkOmm^6"
    b"=h1f(?8b+IeT5nWTr@ccN@*D?M1;0`hMbbZ@5;CXAVZ~=FHs4d(#xstLIs8}>h77x)g~B5Trlp4)#2fd$d%R1C+{XDMlQATy2Nz~"
    b"y(;;!ym$mAI@6&oz?e3{WfD?H^Ndj;_{eP1PkfcKoi8Y!TTt8K>WCF65t)Q^6X*s*iy0EKW=d4!iq{~t?l9&NCB9C^6#C%VefGly"
    b"6qu^jram5h#jEPkeFPL%fu@@Ox?hWN-aE$0U>f!IIhI7~!;}{q21>Qu8=V*$Bmn)<7vWhVm<O#iCIAisP?aU2gM^|R7Xdz`f?U_p"
    b"pvT@`LENu&!<L|+TCF7owX!a(R)=^tj(xFsC2+qTa+qOR)hh|Fr0`kM`nZf&b>%-nSC&<gB7A@b{eW3uEW^eo=T_qvsdS0UP`8iI"
    b"kFff>)w$QGer3Rlx;N-h3-1u%A?SM`H1nY=$p4`@_Bhl37`JWdKYrHG?A9#MOqb~a$N3+|?9tbJo`E*P<YVmD@7MFq=c6^yCAuI>"
    b"Ycu8-Y!8Pm23Qz$Wagec{$sN-lNhTb{2+9~pIcCLG=^zzrpn_gW`$@oo+3^k%Yl{`%qlZdP1EC2_V+mGXnr*xDjsjmp6ANf{eZLU"
    b"YutWTnoxDF{XkSamg}Ln3py5nQK!5&3lz3+=DVEg_)6}0p=kQK`~3v<d>-Zp!zu~j*balTzS%kD_>otEa>t75d*c&YnBj)DijM`V"
    b"Ir6gH0`P{<dqa<{Yci8CHVKqy2zqd{@ys0K*yvN-nM8OsG+R7ghs+PhBbe&p%*@0sIRqzX8GcndUNkpjg6F5;r)wII`-J3p91owD"
    b"q#+)q#A|&-rJU=Z@6J!pttS*%DLhY&u^*?vFM7{#A?+(sD1kNr?k9Kz=DBlVkbnR4$F1A{SAPB<K|{Ifs8_`mTR?goH+oD+{)pz|"
    b"aNt}o=wsV6*;i-Z@F-bKT*|HSIttd&mX&}564L@t!1f=93<+;?^anQzuF~SiRo|e)2WWg{1Avy27ifFFd>nNm_$4u9SOeXuKtJIX"
    b"0Plkv20Ho#ExT{fyHC*08+7aV30i!Uy4Zi7fPI4|#@c;?zI}qGrT7Hho_&J0bnXdy^-1c-Ld_d=;}f)+B50=H{!ze#&cMd;rh_rh"
    b"8E90uT<n=~6QAhD3eTQ0cxVJpclCKLaX?0W5~l#l@Lr&MrogCf7Agaszd?T?XpEr}0}Z-+f!?ett}A$TG=uU5x^w&leSL$@5cGk_"
    b"gzgcvY`j4aR!j;{QtdaX^-o+ps2&xRffnANg@-`al|bYIL5p~QgaVcOIBv4}w83<nJjN8qvhYJUsxIL1Y@{N>se{*;#yE~}ta<P#"
    b"J>htXW4(m2q~LgiV-rD3(F@gpHa>JCu}4ohb%>y3g5x`mZ3I<OE$a{tsn=wrK#VhSEaRBEIG*BIOPkDvVVuIaj>e=-rp5wM_3=1&"
    b"lTnGEu)y(vjSCzXIJR*tNB{P|gQ%b!CLewy<7Pj*B{M2?97|wFu6)2T#WC8IOZxbz|C(Qcn&Ma+6BH<pmpImOzEtl$*;i%ZEmOi<"
    b"al+16!x&HWKs3Oyz(6z9H34ogDP(x^!ZwtrE(wl39IMjjd0rahtq5;vH;OKX;}plFM5-<1imBC<C<++wpYXngW7$fcE>6ak-?#^|"
    b"qR|H$M|vHAR?U7DH~@8y#%nweILi%Y+~~@~aliyt89V$8)|E>dWME)m+DK1$bu_alXp$l5fnhvA({o-?3A!5Nc~apGT6%y6i!%dA"
    b"$Zyahb8(jVqk1jCj>f-0-yfhQ{KOg)=o7Sd3oFnTX&NU`v-ASp=m;NDNEo~yy{9DLhXq%f@IWQG2$~I?VuQL`JW&l8Xf_y<=;JK>"
    b"`2iXP%z1_K2ccE6H{PI0^P}vrZ!ge&#rgo<e@Q{^?q33CT$7~unQtJVU6xN-Pf^xXlAoxWGwwqmx?w%@OaGByBH|n{U!9WTWfsih"
    b"eq>JuTE4wN-;ST41LMVo{IEEQ$Ya!9_5wZHeUhqg<j;J=K-?Z>f?h~{%!=C=XgPlfL?)VKVR(FjcAQ7q0nDH=4>s}>o&co&5Ssh|"
    b"eR+en_fLy65VWi?&@9Ui9-#ZAPr>5s@eB0*QFiE1Cg`6rt@8%$zSJnA8s*|ewXJ;$1kc$$1k81w0wx>^STWouy!xw{UINjPYDj?O"
    b"QBzy&b0hB``3?GFR-h>)g)KbqzCcTz2R!&^Y=6cyH+>ZIWcamwx}b=%)@q=iR44KQT{?b)?!Tm<pcEwXgjYv1Y&}2+ghSBg8}#*I"
    b"ao`Mn1igQQZazS(WPlbY9bTkb(gWT{6u2Vj;rIo*n0<mS-m;cn0vTc;lC3vrXZZ}DJA`N7{_N8*<x7oJK{fW?pc`+CW1zVg=uzXR"
    b"S*R~vnpKSZk#8ys37#%UA1(-~i3N@%b)SCHed*3OfHe6Hy7$r@C6!qOe^Nv5AAw^{jAFse;+d+P&GK1?eWxch3-#$I-Kx+X+=z71"
    b"3N(x08Hm3ASVIrU0GkT1kQeC7!vzoI3kzLy{G$5yq`DvlQhj(yLAG8Nr(%AR>I=j#fmq|0K&B{=;q3*we1}h#`tEPg+8Z=;=}N%t"
    b"d$Kp?hi>E~XNM#qe~jK#_nsE#N&!+$jOZzl>?Pn~fsxrtpZUnSy)15He8x0-)1I>KKl+vCBgPHhpzjrEx%mLirO89Uqw!03R}`=!"
    b"z2Mc*h_g@7{u^}b6Euz9pjV%uwebsd;}PjG9Df`e#uDxY+GL>VJtH<ocgc8z)?Q{oDHc<kw-g?rX+dKAoa2`f{p1Ef?;dK@pscXj"
    b"iP+?!MzS$K!l%VRKR#EIeI)EQ1C6^LGW!_cAJ9}RzCe$p&&W*hoNfi$_yJmDhjAI`!xQx5=al}a1rW6J1GFN&K)2ZE7T-VN8?^fg"
    b"`j1D5>wZ%^P5fUTA*Q?alawh%0cDDu458l=#H6q<qi!K`a#v=D+8<p1Z>(}?tisuZPtY4gWikPB*#C^N|8ZD9bii>R#{`=YB4Euu"
    b"{?XsmnvOMA{&-OLQTeM_`Hwbe9!6D;qZLX-sS9iLI0*VDKmT7^8u|;(Uugb9^B0=G(ENqwFEoFl`3ucoX#PU;7n;A&{DtQKZ)l#U"
    b"`v3OZ-z;(Pd&rBwd&+1?qTlJzkp|;m|M@uT{|~O@Ir#bKufNCh{c^LMpI5)b_+N|7{_k*6?5|s^Uc1*5S}UR3Z}aP=xLkBv9ihv&"
    b"=3-x12;y8^^%sKBi&uQV-Rs8fwy@|ddOZNs`TO&O1%Rhp;n^LQtKZM_MZWrdkssphiK-{```ymG(-(zSZ{F*+xMj?@=P|!twFIHP"
    b"Y%RogpYL{sB^S@vLL2^zyS>%C-S70<i+EW_)qkK`?JvIrOY=`mYc5{)M6uW71&-sF-Ifr~m+N+aE{JhUTrB%QN^7wIti2X5w1t@K"
    b"%v<Yt5%=2tev9iPrr-Ydx4$h{>tFd{zWjYBX1`xS#>e^hc{9)d@x3}8PMh=L`}X_y;c))#e=x%S<3IjG`d)#6f6ad-m(}U~YyExL"
    b"{W_<sU;pi#ey>*l?N_!x6#HMMA^rE|>U(otEq^h>PyhV2UtL$<zwWE=!+$@{m;d@3gXqJf->cnxv)}BKU%S-~F#g({e(mPp89aO0"
    b"1G*(j`q$$2%iEmdE4`flg(R<*O@`~AzX0x@0XwIMOOi5j7Ps?i{{20_{aVc93}K&unbog!eyT_SgvjXT4p`#(aUO5Zw}1T_>!j7`"
    b"GGLqid6j&_)nA8we*1O&K3rF)U-9Aldv!V<_RG~iUi~^BejP5~zpmWBc=1=9uHx)?fCquu!x`ydkmeWoYk%Iv4A`2{x7nZ0^E?OS"
    b"baP%`_9amEy)5QH;(GJF!$1D@6gm6N1bv*J(|oh|wb>mH-{)T=82$o=e#bv5qN^K=`DxV^*sbbMb`$>uw_&sYpx|H4Uw^-XJiyjA"
    b"hyCAi_^^q;vxgD&37-C+3`!HI%vbyQ4#+)x|N8x(ukk;B{SM6i`ct3%Ulk+}AczBD9sji|H>dOIAHOj$M|_eYs%CE1zvlbfKOPVK"
    b"27@INEC}v(@qfIc&i8x+lrbAo=a>BakG~uH_^><XE3ns9d0u_*=Q$EqQ`G+n#<#wlnC)#!(8g-FSS``EkRKrDcsZZ`{u{&byaj|a"
    b"B5IU9seMgBN<kj~c#1)>s3OaX{5$Omzy10@{`2GJhm8J9hLk7#Pc9feZ;JvUo>TOp!~TG5Jm?4S+pIT?{{LCY7iGQyOD_NU>mT#w"
    b"5|}yF6}j9b;Nrg_JcvTO)i*f)|1Hs|KES}V_&*u&|Mj|8lhFGC=D6Rt&kOj2Q4h_vvfzI$AZ)H;h`fI))Ca16{(9K(>OcMO%j&le"
    b"psO-o9nZi15zh0=O8NdieE;(eeY2mR;?3q??D}u$Ixzi@MEzgXz1w!<MwTe}o?n5oR~E=jiXuUZy4ds?rbK13ty_^)+HP433j{$4"
    b"PKsawq%P(5tU51e9naIuoL+0DpQcwo%p9NR`GfqE`hxj{*_Vhw1OQS@+jXXgRZfvW#E#pJ9eeNCmuJ?5XdO%#_2R&?t=DQk%e;jF"
    b"ssb8JlVF31fN8_&tit*(N@e)tCP20ji}vdKPQH9`KQk!9J-u534Ikn5@cac(IRr?wGs$#*)#^~kkVd;yt5i7S=L4G6Pngt9XT1?_"
    b"GwxEdh)dXNxnM$Jrf_3n-^y}+ETm8IJrI5*oz>*l0}9VYs<*)-BYBC6^LMj<&-RUv3?LuLowx9BSIwK;eN}Hh4`$=i>J3++xh->5"
    b"K4sh7fs5sI9?qh}i_6k^lKAzy1BYQrl*G-v1}3cc2zRpVM><MsqB;`CYT7TXp>?7<_pu-EVdoFJL-&36aCqL=UWa$yP2h&JNd(1y"
    b"RM71N4oE++4=kEFbK_q0&d%VE)BM`K==6uZ&WUZ1QQRO!=&c|fzUv--eR1A98yY|aAEmYL!bxx!E}$DQg2DM^|FG*Go}ZrfhFVcN"
    b"<7XZm?CunpiYb(~yWbA`ox>q^mVvvMXYafH-f^#cWNUSaixP9kt@Jym?wih_s}%wyj-SL^Z5Fi>#L~FPd&EFP5Ym+~0YBP61!5eB"
    b"U3+|4+k3RFm$d8^gg$m*H%#F?yAR9~w5ouYxFNL3;Wj0*Ko!Orn>PvkX6*UNs2~xoVwo7`>gc6vTx)|{&OT{)zya4C_{T0D8@@({"
    b"-2SPu9)`CbhSxM<=slLam|J)2jynQIDHub|W9WOJ75noN=sga*;N4^jl*gS1F;IvESu3LmPi-75mhp@?lHkgLDUO!2g&WNMKf6S3"
    b"f^mro=({_L!y7ocrtS}+@A9gpta?9So)?&L%bUQITl44v{zaxmay|i&GH-SRdkujmNGz8##VH*24+WpzeVk8`frT?74z{R2#K+1G"
    b"Sj;btk<SG#cN9#pWh~LXIQ)|}4(>yrx3W(HL}G;tXbnUKJh+h}B1?z|$riEO-}WvnnmIa+tkH5Z3F2SF5et5VnO>7DuQ*q~vQ9hS"
    b"y2szRZ@wFL2kY1|oLKH8jUG?CV4PTqHwj=4rXdm>Zffmm$r}he`TQ{@JB}P*!Q$ik32<<p6%<%EoKr+NSalqh#0p@ILCj%<@JTfI"
    b"LSWJPnZTg27^5Kl>2ZRnTV*Vk7==CILCJw&t*iVdxke!n2T6NnU9T@^INywBD40(V#F{*S@D^ApOaeDSaH7Lv*I^ITrkhW_Cn*eP"
    b"Wuyu(X`9py={9=@>j_&Y0VH2wV>6IwLLXq=;8{R3=2=3nwvdG2(9X_>)?_*52UUsE{(K2DxRF3EMnG8K#){Q=IV({I`CYQS10nj!"
    b"JdA0Akn~+#o?HMc0Vh$z>7E|S{@J;M6AB~n^mM<HFLXKyQyIoY{<uq5cJLVZOTZ=<<&t>mBkCkZow=_ShadVo;!dG5?3IK_rYx6v"
    b"q1Pcw8IMDHIZi~!6(agc%r8EjyyHT-llhJ3-j46WHS|BmsfDF=|8&_o$*~BVoCLw+Jn$DJq?N=9Ua8r=w%Tp0zQ40a@}+u>bBAxl"
    b"dDh%-wd@?%WYow`6$4&hCp+`h;^j=&qi9P_q}=ir)^mN53yVZ}DSBd)R0)$;SOd4QtW~&x*UwkWksD*rT-hmq?-Ey!{lcv}Ey)Ek"
    b"NQkKS;&W?jYYT+sF=~XIhTz^|V=ltG0N)8ZbLV{sTzct7$=DskSzi(a<$>8M;^7~cb5gm0So`Bo6)CkNfB?36>0T4NAEaDyZ~c)r"
    b"wR_qbd|g%*rrs!+mgwwDE8#hUDjeY3sLcaGUQ+?NWFIZ@;764o4~78Qsa!)9ukc@-B9y)!v{sj4DISwh4#M~Wce_NtpqsVF34V~6"
    b"TK{B0!7snu#c#F8#%>A&SWN~JC-n-P^LN?+yd(*L{%tw6=AQLs8{b-ATKFrKv8l-tz7Z{!zx>h>EhhCZzpU?MTdz0L)|2T}wk{eM"
    b"5aGK9M}a|r&RT%+rvcn~4&Zd;K1A`DV4^Yun8L{f7`%2(n<z00{3bsUSWmU+6t!5>hcL=DrX$teUE6G@U@gA-Y6n|Sr@p8oV$mA)"
    b"vg(GTcjMu|PdC!}c&0<6;LjyO(l~J{7RVqsMvr(uEBT+dO2vj+b_J_pEm5ib1$VNR0{;PcfK5UEfCqUE{<j(&@fd!DI>XsQ-=hll"
    b"=hgt;jlFnm^?QTEt@qZ+W$$(8=%@$GLI~0yNXtM$fmct$o7t8({$ZH_U92hqOXyYH=H33f_P7Vz{Hw3(j(R^uHnL5xw@Or)COUo3"
    b"#G~MiBnj|;0#arf<#X$?VVw_-ka>+Q5Wg$dW7E3mox89mkM)|B_#oRyDBb|0_CmJNsK7EdkqYr6V`iH8vR)e(zTAPAjlda~vF*!w"
    b"L5UWX@VUehh&u&k>J2L7L7~sBlVGwaD$}GgEh^IwZ*CW=`}G=j(NX=U$=Su_r$*;7h+fe$A%PO8IBHPSa(k*=5=@!#z#Avl3X4e{"
    b"-h#Y{YPWE9lUR5|fyjhKLC_-p(ITvPZ4KV&EI@)+C=o2k;1E}Z5hIQsl6ETd+x&W4qL`)gOA`3|&It$`=DV+~_r0U;xpmP$KkN<$"
    b"W<6{0-5IobG3=e64Kgq-JQtzC!~W39z_cze;KkATH)qyq_w3SqchWr`Qa|6m8(M=Cv!8F@46HNg&0F{{1GCc|SpVbBezjGz-u<Kb"
    b"?x=fuZXJLqU>$$+=KOpp-tj3fjyAmNz-^tB+wFRbbT2rsG>>Iq2}((YUzg2yse&JVRTjbH!c^l^eT|SnK|h*S{9CgaRxFzeQD7RN"
    b"6iAo01q>|U2Xc6pU;}{~jHaId!Md3~&2KH>14nq)k8biT8KPeu&=1cp|F)dhFvBrZuQV#q(^n1WHT1455E8dINLL_c1#yD3y;iNl"
    b"zYW4o!rVZxo=&sj*Q{XSS6>)y0%5lpRxrcM#n*Jr>H*r`^X7oF1>1%_=j+=F>*5iQQ%*Bj-l~@s6uk18EVhzBaKKQ&g0AgnAvQA*"
    b">t)fITOa}ft(f%`Oo6mzYx;5uE(&(FwTM0B(D72zyN^QRtx?wkysvkUYjGP)$JU47iD!dZLVF%fB|j%wiF&;v`bg{#{KWsa#G^R("
    b"2oFB^xm(eJ2|5JNYeuP^ioKlM#-mon9s_MO9|Bpllc@`5c;<PNpUdKSFdBp4VW~DWI+vCo$KHd>BrjBuL`|(Ls&0MLx<&7>;|Rp&"
    b"7cK}b$->ScLBoMlTA)1M5h7N_c-0En;P7>LY}ROLHTGLn1DnSR4ZXsO30l{gmf4xrJ>74uT?BodG6!0P1j9Z2lv6aP!>my&GnNld"
    b"+{5#;<KEi}ijz|~zY)MBypb0j&$X>^M|Hkd&{z(NqMh?7seAy6Qi*{*liV3nNM^hYNlLurtJu}@)Ftb{b!qCrvR?~MO#y_iw@WNr"
    b"@vG}C=uG)lQ*RQx)@~CAY0_vZ7d319EtHD@8puWTONhcK3IHoxH_7h96*Pi!9LoyGu9g3Y+-{>z{4YJ*DgP0sjiiSi>z{IDn?JFG"
    b"%rsPrNyJKP*ReKM-dkB$maKEzyToX>8fjPa_oi~dNSu*}S7VkBK5f`gBRA|i51Yna-?Z;E1=?JqAW}wVmd7+Pv<M^HuKo~(aGDbf"
    b"Rh<JlFWF!A><Ut4KH%{i;@1OO@4R>chaqaqJ?j<mdBMXgG%!IvcN)%uEdUhEZWgz|-7OZxzM)cd5zMUn(1Tk2Zs$Z`;^}Gc9KgXD"
    b"GD|$7URCQNh_~k9V=%RjFWz?W-e5UhFbjzK%iwM~rQ-$qH3}D7bctLg1qbUk?!#p1O<mb|={ACgyn{h*TS^ARpWL*^p})}I8;b5Q"
    b"A>)RbAC#b0CB6GBW7AjywR|{gmz2KR#uQTvO;lLfCXThXssWrta#eSjVS*lqaFVytxT91`reA$kYQ74~u$VhM{~<A0s2eY}1kVDn"
    b"uaMfHZk6;z4)$9>B3!j<MnPB=DtG5SX4+WQggy$iYoL{H7k;d>AR?Z6IpaH=`!HTCQS%(kfNy(y*(<CF@CL9((_o9PGC-o73Vnao"
    b"I-lcT0D&hXn_gLHFd?pt5FJpZ&qhzkiBtjFStKn|2udZjz`1x@+(u~U<A3mO_{u4@eL}??^rQMhT<8Gpn|m=VoA@p6N94~Rl4vHs"
    b"|9KfKRk>Jw<IN<0p_Q69h8E<5Wjw|E7NZgIEDrum7jok1U$9-ebVB<Q(&&jd@;AS|UEEC>UMvf|8=jtA(32OdZmm=YKhW(c%2taH"
    b"Tv|R7C2-cqz-vc<3~)XqFo~n+v0^Qt{EN=Th5NqSAAsZo7-mak_}gFq*&4wHvJNjUS>!r|nNC9As#hIn%Uh1^7a+iZ{NjSZg1W<D"
    b"x9@_$0@&Pi>#bdP&)L^YT=c%}o^XM}dfQf06+ayI-gn(^dPl=|P`u&PGH>2>NvMLR993y}KJ1*hN9RK{^la>9o}cv2y7<CrHT6!t"
    b"L%A>4Db>|&D+gS!{l2iaf|;pJUBF#Kmm#!qQPcx80OUFVBv=4{u)X~deh90xAi4=)U))!t_-30Vl<NF;zI_xXbl=340N4>;9nEf*"
    b"VRB2*N=~y1lMi!moxb}^*}6}x)A#(iMjw70C4PweEQ+fyaB<1(z`g9BAPT6SJUmqK{>BFyUiG89?Yr#=2<i6ZVf(%gLQ5P5$+rFC"
    b"_!}Utt}tqW>VC7eKW<ER>ieVJRuFiO-}1fv{bp@%cW=M$)q<VTWa2o%{{AS~nbZTP)@nMFy}i+RvNvh&)$JGhZ7M+AvtC*Cn$r}2"
    b"=ymVxsQaxdQFmmS7stK+={KEz*X?)VMI2zq=YapE*v8Jg_3x{t@5etnKa~-OzelR{{Xg2sE>?Tx7e}4`*EojHYoog3)a(}*owF`Y"
    b"%IEc6r_tCIPuw^BY|^MV;n@&RMSRe7#``{0d(#&PYJVPhlg4BOgSs4ckLbz1KdSpp`^9;`bN04Nk0z7Rq_uCq=!+tgQLDMTXA{*1"
    b"B%&oc?Z59f9QVD`atFgse|TU;lFY(LLOfRao^6XbblSLR${NhZc+K!?3n?w3+Hx`3+QTO=KKtx5x#1<X-SY7sejMWUIo{0!cp$bj"
    b"ARE;eFZ#hU0Rns%-v<rHDs_M)-v(PwwWd+)hua{S^4W*#nBHjzf#cmCo((UCx(&d6y$YO-xKi9EGut>!{3pJb6?VP}*~3Deg@@uc"
    b"A9;)9MQ_ltNIU?ZdA301IItR>d!TbOJl=_en*&2a_5i|AI5pUT(G1b%k<AeBE*9u3=`ff*0tnmKf;aZ&FtS$_VZ#|MZh^Am<T5vd"
    b"TWAo#j75I3E$oB<2?s-5sp{QWS~mE%QAB2=XyQO~4CkT8VhWtGRa}b~lBV+?{rK>FB)@0{p-vEfBq;vV9AS%>o!Jwtm9QoPgc1ht"
    b"^k~rgM}E|4!V_fT(oznUqGzfY*Zj73krvylsb{K~!_UyniVc-64rTSd8sIVY)jEXD2#Yuhr{Us><(od=b+Hwtx+3pB!pgzp8Sn?*"
    b"j2JeYHK-k<<%t(AZt;%w$$ALUe#5G_wxoiGCYLVAWvhclG=D>@AY`c(jrO$LNFVSdhJ&(V_0LZ=v?11YnFs_;0P-AlM}!d2`dl>p"
    b"KdAL7!TS6qm<j7r?$D98yZXc<b02vB9v}xozkwA8rab-4SDxu_am{;xdQ*BZ_w~ZmH`iOxGmsz7qFEs7;f-wWF<<iH{cZ{|4ydPo"
    b";OdQ;z+?&0y8bc&fz(a!Mi1ypR4-6;A1g|=HU3-OrMt><s;E@vmNrv_uTrTuZhYTx0^QW0gn|+cu41884}C3LTVGLMQ^bS=5sz;j"
    b";fQ|zV@kY|<p^()Uh&R<m6Aq8l6W~wlq&<!oz#S08nAdX<6fL?m}5jd|H%h_+w=V;(kVfJh^ituL6w0D2GfbC##B(4RwT-iK)|kA"
    b"-vsQe5C=a5e(HcQ2>{XJfRw|Eh*RJ0y>Lq2714~K(b%O;2<<#MQ}mal&p)>1&8@st1968er$GA9%#qRTiYtin>J2RV7z7-&WLwUB"
    b"v|qW!Yqg41y0yOg%BnZY@N-w!bjTXmM5D++w}2Gc_zbl~u%mC5c#jnaen2iM4QC4kR(<ZY8|_SUHJWqos8H^d;DB^0R;#>ePcCO6"
    b"`XL|zgw`eWts3FdELq!rJ*R%>zNGzVWcopUAqx_k&fPNIS>}oWBq#;by|d1Qyl6OlF9W+_6prB(Fzr6Z?Z=m6v^kB(rk3S%>zoc-"
    b"wb2x*VHuK7QfLhZ_qbQBK7u?9GRp_Fa>S#M><_KS+V*3;T0A8%TTNQ6l0YP<Ov)bPS&gQnT!2X%V^jZqtI1}Hos-MLH3aU%Tt#Qa"
    b"Dw-J8%p=vWLM*4SQ;ZjMJ)K1kx%Hd^Tq(e~CQs=~^!dF}$LIo061NWn`CU7ZII0JUcHhkEmlp=D`vc+{AZAIBxCVI;Xc)D+3q5uZ"
    b"k$0YY4<5qt;&yvVN;|P~(VQ-KG+MgLl$5tPJ<aU$IH~KeP<N%hbM$vkO?x+K7}cDV48y2JKL`mP8@m<c2I=3{ME6+=ZqQ^2Z|8;A"
    b")HGYSMYU>;3LCN%*2N*Ls_#(ER$)zHeUYz<g#5A5SlQURYP${HD&la^H*dL7O$4kI%{mbUx^<OA4u0GvRtfhx)O_rft1HJ#Xx^Yv"
    b")&*f_^<nXBQr~Km{E%ePyxr`|4RMP4!elu|c>@)?+yeR!IOIRT4^l^ym~@oTo^b^d7wpDOccPjw*nn2a=s=k~7~+cTg>+n<1PlLG"
    b"*~X8Ml?G9%LTt0-_7+PZk5|M7!avuF@jD}DRDxg$w*<5pA$cHpih#Jl0te*N1^nNZ@>o!&x@bJ^<LQ!}<GgrcpN0u+_?ubAL=t4G"
    b")I($Lmo>OwT1wu-Ybf7(Z6T>s4_{kS_}ifQ%bDV`jrMu;(Q=W5W8?t0{M&GjfDa1#Wq77dqX)EyTqb19UYh%at^_aRcZVKXP#8!|"
    b"hCDLDl3E)IK>d_&3~z2t=s5b7EeIebZ04W1@|Rx%LtjoU4B-Q37Vir7NbAxcoP?}T+L~EZZV^0jWMP2QbYQ(q2t{!o0GRHXCWTg3"
    b"WSpX<*7%5=AvEEbwSLTeqcj>k&LiYA7Pm1uG_xpRC#aQJinCs7(c@?l`O#F!APm~Nh0_sL^RG~DePw}&5s<b4$y3$p<#0d~h{Ht4"
    b"sw5bV(e2vYXJx4Z!5#EuN<$<v8xjNVQ`bf75Z5iCBtsWJVxyv&T~<b`u-(2pjc(c~s<C_bLjBgLK7vF0?uz(EhJf^yr4ftXiO2B7"
    b"tmvwC@NAXeGi6lUP)2=!k&aB<LyM8Iy`dZi9_1+^LUCE&74%xMe|5=LiTkXYxWPoh6TYQ`+7fUJXlwz_o-Y?$(PV2BEob9IIN@00"
    b"TEot5AvKGz-?;5`q_h)1ag<_mEYW{8SqwnbO?#2^ePui0wpwQ<2g*M&Q(eq!cHM*&j;O=->}rrW?@D1-v7}C{fd9_GRQ8s3->z6@"
    b"e}o++(4JDMj)bVh3;oL41G2CM!brx_Nz6UfO2vogsMIr*iqu)KdCBc4wZu1wmFjnvV#y_^J+Xex#b}F^E58Q<sD<aQ6wdSt1V}fx"
    b"h5)NpRu#@W=l;4yU5|&KfMDPJHU#@!@reDYJ^_)4Nt*=^t~?{$I}cclS)lQ1c(jSHubw6Sh+$Avot&4@@8ukg9K1WBUH!tE@wGxO"
    b"$Om$F6j+2*yb~|Bya(?|@pD`qZ{?v!)vmY<NVCbt-W|mXXrsL$e=774$#NS_Yf{Tje~OMHRGP=(E8PJxFI+O^rqd&eh?0U+QZB@b"
    b"-78lNqNSAk_*_yjre*w;Thbf>XqZ))1(%P55;vabPfD57Q(qnRO<yAQt;`kL_)l4zT=pQ>?-X?71}-BV@s=}JzqH~xVb@Vt>5Uk1"
    b"=+&!=(2@spR(C^7XwzL$x>PERce}VE42~}#ba+C+oGy}d_i<7GE&+qwiVjVc7le_k)c@##yJWR$AXz+E#%)|PanWIVzbaIw>nNVG"
    b"7li{yMD_rOee?$u6DTjE(8mc_#Z15e0#gdAH&tuu-HpcH!D=@{b}%e|VTB705W&sE&JGfGswMNDZDduYVGht0*xPvh9iXJ;PnUQ("
    b"N!U%{c$VRG0ozf`Ip4F1Ns?j@lE*r6JGhAWrH*l&@V_j3t{c?p-0WyMMjO0(wOSYV<3c!BKB^PK1@gc&C~@xWp<?ay>aNP)(8^~y"
    b"4NA7)$#b-}N5xjhyI3s`cO@sy_eO&2Z?|jJdbMtbc(F6FFVqceJBKPl8-Qz-It1gPN{<Wfqj%jmmjkzRdDI&o$SndgFo_V8<&+??"
    b"l@(scYApZfmb7gYx3i=-Cs$m)`NfOA>6Skw*(RKs{^L^ksfukUP7KkK3R#n0Pi5bzDny40tK{A+XEPW=d*va;=aWwPG95GMpV@)3"
    b"*?8g7kTHFh3bD>dU8xDVD;;mmc&x@$lL&55i9FAtoWk|HKyOUu72<(nwpAq-0sJT)XR75mrB_l)r%SqWF-O0m4>@2AiT=$oSme#k"
    b"f;egS)4Ok=9Fp_=(n=q{)=o?4LE)W8`cbE;2~ItIogT798v6{+{ryFT{NmAy7A)C1Okf@_iwg8~Jua-{(9P-j-0D+ht8+Z;_Td=Q"
    b"XbV9(AUc5omGGeS7K`9+F04*r%`>q4sRu_6xgrVimXuim9LfG7G4F|1jdv5lB1?CEFG*oFqWnhIzhDK65F%Y#VGvM}mIf7JpHLC@"
    b"1xR8l%spB5o6DoO-JxAc$<)IwTHXjCuu+&3Q{5rfkLfM2fvb;QynGO>a67NyttfS*{H(kFXE<j0!T?)~*qf)_!=4w%u`1<+q)Nd_"
    b"zUl(62;zFl3_qV+9U;<eUp$>RL`AGYtl2yUe#A%B2C}MrMJhb?3qTnW3P}SVB)&JNIEHu{qjj){Mg|mkQCtT2F&yF5;xQG7jfHeI"
    b"Wp0?yAoQ>T;*v@)ld=#d3+t8^PxGLJ!e!NU(IvulbF!vh9(^%zLDx#$IIUEQ;=|~65z=fUNtSo)OckK|+>#M9$jEKgbgbp;kgdly"
    b"=V<N1!ZUEIK;YsMK89^IhUJJuT3*;&_%K5*(B5Bq;_IsXHk_&OBDIVc7EO!L|G=hh%EX$iPBN4cNraDB!$Ap3^&DHfA?g>R@oIvC"
    b"3Ud|gp+ceEaAD29LFo^=s*(uIYdu~Cthk&=-opTuW+zyXEhtr?`&nuAw61?Tp#nfhz4zVz+iWljHH36|g$6<PFf`21mLT7;K%3ZW"
    b"hW9-ChMz(rmJ<Bc1nhZo^K0h9oR2qB)Z+^Qwx|odcp9QrJB6WoIhKODP$8+aC%5|fDZ<a^*2Uqrx-m><-aNUDkVlx3nwP9GljURr"
    b"<dEV9vOyoL!gLH9;XcR!133n-X_1W>k3(UFt3>tH3<YrfF6=T2?UWG=u1vQ5;5vgn6IC(GS*)*#(eYHPgwO)g-(e|B_A!|r3nN_S"
    b"A!MAxbSd@A@B=FkFa6kZlG-nmblmOLq@O=2dcc{46he&u>Y#C577x`t(8B_6;ye=N1S|CF%`9Vf7cEkGD<ke*nF3kCf~%TYo^O3s"
    b"vErh(SaMPF@3-c_J_Sg{#M*0aVgF7rKulc*1+=H1gac}A3>?q}d2Kn=l#105WOx4S$*J}Hf?OQJ`2if;4IK^Mf;p&{W6e|_wesj9"
    b"qLgjo4u7+WP5Y$}X`@-B7!elxDLll{>?XD5pfJQhj~RE!)O2y{p{YE&4&taJI+>(Z*wCb|aO7>CpJ1<IjnY}A(0Wh}hILcc2l99Y"
    b"Px5i0Fu*h};;7gH^4IRB!Ube=7d0`@?IJXTS+|q$V;f6f$t`@kywGgLtBeX(6F>PC#S1Jk=C(G{{4}LibEf46r6c(d&BuiXenVx|"
    b"TA;+}Bn4%uF)jM3j?k*O=uAnB^AGwsMPxG3V!NOlP#`xKCA~?BC}p$0F24#T7IlQKrVDzK<x~Y8KF5`o#5dSQwq3SfL*J}_O7TN_"
    b"A^?s(M|#Z><|d+Ij!j(mD9;0o2Prsn`Ip3aia;mS2W8CMAcOP4vzp=an!jC1B}`V7w<#hshv0XbUx#ljl?UPr@>5niW)%&doZPff"
    b"EIc1=q0~=h!PjEf&S8*KjJg9)NKu{oC23H2b=s+vLo?J?Gd1_yMHr$3kUk!59hW2%O`B4D)vOwnx>yVB%gf*9KNW33+UeKI>Rr~("
    b"uXEuxYwJHMS@)1O{+4&0#jbDNvm<fi=gxwNT>5woT%i_EFQh8+`oqvHfA-mD=jiAT?0<R?_E9q;#4-Im<i#Y(7@<-4S#}84&H6+$"
    b"dMGh=Bwmi@afGT$iZDA%#IIbrCt2Vredphe+gJ3c%I+I@6jto5JG)}f!#Vsbn$_@$KK9nuI83ng7L?lp4gjsXIRY=#GA@a<$cNas"
    b"cG^b@4hns!_}&~{LELD$m@gN68;wDJ#JBJ+fH&>>Ud<p=2&Kv!5-l({z0nf79x*bZ*2QQS1TR?tiy2>SVT|X4>vCoq>B?;;qxri&"
    b"x+cnixg3a~ox3C!H=EB~Y*y&l5K&xpQo~@Yu8YA4T({~+^QTf-neZJ8-zFYhdIc#kagN@5jLR@!yft<SpGV=WM4{9b!oC-SB9+^6"
    b"j$dOL`-i+7y(b)kem6X&#36Jqocdl8yf+@+rXh<SMbl(k+%Zia-0<$E3VV{s6+33i`{gReb!M#=#%dN8e`dauFU+hZGYV|%S@Up)"
    b"R;;7|+PaCNv4}RjjWOWJ$*AyJR}bI-Q&F)>6#uxArfDfF)3+Vy>6gri)3o7_bpe^pWwD2VWat8l@oHrvhQK-?u#vwAfXn~*uhyP*"
    b"8b;}zFgA2`(7YyI(8ejVpJ}E$+gg15Zwuiu#rX-W5;}s1{w-=cW`FzZzo3>5(85~I)G}l7vS|3u`vFr>+=a6UFCnQD&1(+4f3?GV"
    b"nY0*>94;EmP}pcH&^o9$ugleB4vSbC+23P`^LqKJcCAl5h7W7dd;+KWrB!!!In)=aJayQ)v?H1E4ybIJoCcuJtj^%D*R#u7N0G_X"
    b"pjJi34x4goh?0!yE;~6?B(|&H%Ho2u9{DjbjvNqWIm4h4E^2*C_E$Y<n<onfE`k)P%AygdURhaR)!wP?DO50ehxp*+VrFNi<^%+u"
    b"Ww4Cl#1S}wMCs!%NR{Aw01#44Lo|Gy8MDj>qfv?H8yhb*Izd^9VBF>m^W0(BiYk0<IE*(3PV3sVjm``mtNo!}G?mZv4X6s>nwkZ<"
    b"`Lqz|E4l=ea<HOLs+Qg(`EaBDq_bppM+RNbL|msu$VFTi$1ZZ-FUQrFHHVypO8O2KOPsh&BZ0w0K3p$R5qpC~0yO!pJHYy4><xBj"
    b"l3i+BdJqQvgrX=psHy}G(dH;GOjjx#p@*s7Hj5P$y^|E8!qKREa-8KZ(xJ7*U)jkv{}HBK3O)1nB`#CB>}G~V68O`$B|EEa%^WZ+"
    b"FJPn<<Z?q_XpPz;<3wKDLa$v;G66H#)>osFo^WmZqB9s2%!Rl|q*&*`6vZB*8}pl$)VG=4n%kKm;POMk!sTs?^l#=+Ito(8u~~4m"
    b"z&*giJC2#31aU6dtJNm8{he_TwDxzJUSn_4+Hpp;(YUq;PwG2?Hv)dfvju?T-bweYb4t-DI8KI$@<RFJM4^87q+1Xt<R)C)E=L?8"
    b"#Ebu&?Co%zkT{rvG!Z1*G78Z4Jwn~abT?+J0{)xcnHEQ+wLhBF8vb5u<n8S?{Qa7@6O8=vD45i1&Cz&wx3=r-G#Wc~C^c?6lgW4="
    b"Q}i_^qy6#Dc()~c{SUoEJvxcEQ>z8dNl>5c!^AYk<6yMokM^DY$#}H4Ti<Cm_jg9V)7ok5v}*p|$aA0*wdQ_(0yq)WBvcHWlR~Yv"
    b"d?(ncV}iZOULES}*G9XwR=v^M8`UuWiRbL@2jl(8{_cLuYfhY|=hw%hW($DsH2slUh7M+T`OZB)=?va!@auby-++GA_gb}@KX&TS"
    b"Q>Wgn`+hKSM*hyu{<t-QfjdESXUA*q?d&$1P<1zOM$Ycuo|+2*HxslW9ntym@t`}TcRQI^uu^X+9M5jE(K25280SP>2#JxsQ}?v<"
    b"wuez5Mm7j?@Sy&^n!dsC{P1h{<nV~}UCa|r9;y^v2xFdFwo|J&x15^OLbeC63aGF?1{I8=#)GIS98I(2SZym;MWUWI+Sk-|Sziy4"
    b"(M;jKz3jQe-f6e*4h}mf_`2b|czf9$3|$p+=Ih?s5v7^5gXsjv;Ln$EF4%NWdl%tf6f#ui1j`2L-2VXJVQ|oM48znVo)xwN#W7;;"
    b"4aiVwV*iLg4r+U&pX{rHgRMI7eGZ3Np#UdJ?}-^*q{AETL+m{zaB(><V9A@$1=Aq1U*QAb^<Wm7&m52!adZ=VcX#T95PU2!$O2<j"
    b"rVMmMX(I)#BKIWHmq1HbIN1l-77V}!R&=5A&5?Fbi@%LWI4p2$@=UMZ;~|e64lqw2f4M{P;3i<y*un54I#-{7lp;I-51kY1u|@_%"
    b"v++`T&$15<h4$m#eDxIu@Mgd8FELm=Md(xS*z1+z^pPK#lOga%VfLP7K=pd&U7Z0nBqTK}Dl9o$@i=;*cJXejZSgz4<QB0dc~_?1"
    b"IRYLz48aN@n=eWV0g6yzOLsmmW-2kmOVOm08Yi%Bqc|akGlMT?9+k~DCwH(wP{xw5!}#<SV&ba`N-)ub>n~w%-MP%|WEDUs$lgVC"
    b"+ba!8k?>T+weQp$VZ2ThPEp46W*BKH7^6aHa3mNg=A3jb5O$zSiKG&=)h=b|pb;qjA`b5nND>OS0Ssic@WNRT9{{<#34wJ1>c0hh"
    b"xq?DJo4!uN8Aj{HOh>Rz>Gg-;kAw{rE@QTBn8rqmmrz+sk6P6OBkiJ&A}Nh%TUollm0PkRUC#=UTZthiuE>y7bIg<~rpOFTu!<MQ"
    b"Uh1QuF&0h8fj02#G?QOd^6(oBqDQRrioOCCE<m9B_)DPmT5ZaeWLXtuD`+LY+us9uv8`7{`vdD$rx;7Wls)7@T;-ZM&pm=)F~tKp"
    b"6f(m|XT72rew$8bU+C?CZ0C7d?IT$4=cJ_y4!|||bmR59Ca@;WP+OvCMeDhXYAIGz8oDW!TWS?Uu6-1J(YSktNSXQCd8T76IDNs}"
    b"dIaAB`Z2<6VZbq&=~tecPQ>Lb-@5@aV+OBO34ug?>RI#UNXGOO)H1+rs{%k~(6u5HdKubG%-@wJhNMwIsVY;^l7U*b5+zB-UA1bd"
    b"H@6wFps01FOV#I4B&Fh%h1cnfrSeBE_DaE_LJ~NG5~C2gh){J}aPhh7AXN%7Qn?~oL+|T3kPpnUWgWu75P$r?VcrKvRSU|isGNX}"
    b"%V25+j~{=*=uWs|39MhpD^$(IaY^-ixq(npUvnIPpm8`Gj{~Oex8M(cq}oNCOr+u|8bLAtt_~^zrtq+Wff_|#TFni|$HboKU&uM4"
    b"KmOMRP=Py)zKD?;fYMvhQZYWsG(uBbARS>GWCn^s6WnyP;#-w0X3)l=lothZOR2-SLP72Ta~BA8^!JZDt?wU$iTux&0|(+G2Y+>t"
    b"oyY4k3IQu49A(wn=$}Zu9_f)ZrFM3>%xxGQ&an(x+ozODZgg7Gq-a#dP<YXzDZVZKf;&8)E)&{Ce9{t)Uvr+B?Bs7aQ&t}+#j2##"
    b"v9Rb<bO36{X#sb%+1a}Ca5GOZ{YRn4iN5O3@+f?M807rQ=B1?Q*Ppzc8pDm|Mr1vMK87T9bJ9xYx)YVon$n<)4p%_9Mrx@U#($2{"
    b"Ehx)^bX4>FIKungsf<=i4Fu?CnP_f}z}!;o>#BKVnin*z)!vMk6QVmo(GGo0!9!89jrHfk#oR)X=II$BkZIyr#Nf7;3ErM75^3Bo"
    b"d~Ri~8DX;Uun{2%N0i!i!XBZd&43^H0#}p;trz;7(ccXSCX*g2ou@ek=SWuDb-h;cpWROC212D%&8iBYyCPIH)ewhp5{jo)r+I70"
    b"#~PwzD!?6Q1-;3!=#@g!vpG*}<k)T(D6yr^n@w?mlpi1W4l$W_-PN!a_HY5wF4Vglng@+vRk!u$e9T~ibS+;%8XR^MJi^8n7|SFC"
    b"V_;(@W8tzYQxPL$SZ`TqSOj>ig-KHCf`1rx-ny5a{?LfM+hmW-e)n?FJ%R~*+r!}Kq){x10u@nm58d}E(U`-}>a|8wJ!{HmJIysj"
    b"z9bTriL&FgejuL(&((J*ssVjz_@aJOK5I6{HDTbD855fEz_5N4?rH~=0h7{Eq5M;!pJ;xQoe3>veX8(G>y&@eBJG$lgv5%Yy$VSE"
    b"zBdh6Sp-<jS5NKi=C4quU3cn_C4NeswH{GuIS=9z`WcDV(qoW9bQl!Ne3dp0@6#V<A=w41t$Je?paH>KfwDvVNxp1JyIC$M%43HL"
    b"+Ap&hCx~*<js#CGN-{mh2tcJf?-BagZaC$_8aLz<mqz0?2a&)D5X@ZIL9^mgyx)-`;QrB!J~JgA;`I=e$>S;jTtMT%R~5t^jS<wd"
    b"MSz{?S%Z`Az^Szkts&Vc*XswI=6Z`#*$SIoKtzu+pkUT(<Q<T9aK7u55g_qv96U;IO^oPK!emDj_0Zv6RclsAm&?EE^loRoUOhrv"
    b"wC-V1Uw}a+Cji^ax**f2kxV65_VE41Zms6n*Hx7>?Fz$qQYXvEiJ6YXpIe8WVXIYdSn_%R@#gI^90%x0hD_FsGX(;N@WJ9;j&t_z"
    b"=(K0uL$PRs*$AlPg2wFZ(=Ra_yEWsNqyO^j^sByZz&+~y#^a@`^Xb$T;S;ZF*VZemm4ELqW0HoYtG)4Zv`n5{3`0K6zlWoC3{v`?"
    b"mwa$xK2;m?a$gmkF7G_Fm&uh%$sl{_0o`zuc_@e>jfaBF;9e^tXJ)NT`K+F}c$2HxSpbFIiCy+;`>Jg<YUXNS?jaTR3Cq)iQcmnO"
    b"X<{xWhcPz=RHsA<nd6{}SMDSZlww=lJ$_%c>fZyGb=BGWM{nydwXOZF>mO^Cy`Ss~cMm4Fia9Okr6Ny}l^>i2YL<c2R{_bVs9HA?"
    b"F=1_UM$%>1eKUE@HD>`{hju+18IO(xb_UFq2E581BIUF>idE$DIUw5m5Ikw{MMPShYcy2p9|D_q)E!h&l*f`fN^#^?UfWc2kvo~n"
    b"YWU{!Dj!pYfg=kJjZ9_XO`irY)oODhB{^pFl%;;@NwvL1B!#p@_HVrn6R6y41jm>F4T{V|o&{4t%#2f*x|*Vv+&XEQ=Kz>9rEhet"
    b"7lqx!`fBf+v%9)cfgeRHGLPn%B{M?|^pZG(NImNL66}#xvbm%!S>0MC*Se0)NV}6*AhHUnK>HvcqC#C5OU85y8$nwLO_f0h8cDWz"
    b")pUOsja5uLjZMQdLCykiMjqOiMaPD|I7O$5TpN5;F!AOARWc4WJV#_~@A^)0-4*8-CNkr5yNEa|-Ynl9U7?RDYj&=Gc&|<Av&j?!"
    b"Tc!*0M!it!RFWP#r0R#6=b-$YSFMZ#D`C1IT#a&Bi;aN~X^ll}4D-rB!6AZ9D+#|=OspJKTLs{7cFcKH^Yq7Ty#7sQ89%hE75FvF"
    b"y&7N+(Oz5iX3L}-Jn{{YiN;K&uO(<w5V&{fgIFpmw`y~l6k6_KsH}2sY>`if9`GbnQ{V#e?P_BS5hK5~^Qp`!OCn49AYCr!0(H}*"
    b"AH>mYV>Dfny*EJ_3H{R0-bI7N$||278!0+s)#}C+B~R#hXm<T+;Kf2!C_!R8hpLW-Dn2G_4C)O=M`OpO#5W_wtc(tzM{_mntZTdO"
    b">upn@^;)aKDSwFRuJ6@$i1}_7@!nZ+FB8vnTF|1ir?p5Acl_*V6+n@EsJ^o4oEW%C4{Bx)@~Jjfb*0u?u_+Cq);P9RFV+n&JAML`"
    b"d6pe1&)nMnC_=pw%m$+|d5GtS1Nc(h^$lX7<|Ot!5OI8D`l*{*ZPd+L!JXk|V=rRxSrJUJ7mra@fI(E#u=?qZ2P=|fN0d*GkwGL2"
    b"|I=V&ngSK86|JZR@~@!AH_0U2N@>*=P}Mc$n5y30g^`Q;=RmUAWPie8xY`6U1)+OBDySSf^%<py_(XHe=0?T^M5}GlskV@2Cn2VM"
    b"Biru&`LKI9?46&vC!OKpJNNwT<U70k%wfVY(pNBvGBm9S=UN=#j$|E_t%`zrOVaa_%RINTGDQf~T+U?ffOLr|A0BmB!<f%4QWsk6"
    b"cuPA^1V)kZ8pqLHIFpWN>b_-+R}ywY;ns}f$&9ck?2FBCc=XWOTYUhzEMbb-&CV<J%izp%MubLlD@_d3i!!q-1>AfVMwaArn3J_6"
    b"D!*Ro(x5q?xV22uON6}jhUnRAfiqvFaxvfQZAM!}G~?{%H$#3G?tamYbbSkrF^nkm1y^iY)%R8rdapw9G(M8dL7`HRsi{;~hS@wu"
    b"jAI#t<aGY7M8tA)nsYYFVix-EU6oqHKsf!yYxygWW*TpiE~r`8v`7DytBWzLpI=rnHw5d=GO4a5ZA{nb-xcvTbCiGwsFH0FD^)}o"
    b">WwvoA!XjvAcr|>kfT6*8484tvorr?n@iT$v@Uf5&k!WGG!V}In4KI$3kV7UxC#rlc!*f%jcb!oSZ6?HP7Nrym-RFi@7Hou=lHc+"
    b"4#N~-T0xX}c(rUbo)k=1wF%O7g^!)(alR=r)`*c16Q=tSCPG1(2}YcyYb;l*nD9#NfcEsOb_|brFFRuV6sgZsp_Kc^8L=kCbtQYl"
    b"Ft!ke&ep7fzp*-3SK6n2i|^fK!zpF(sjzPnK(1p2kPA1uahsLHv4ZVE&<pNxNq?*QAZbf>7on3p`T4TKbKTM2E*O6nljTN0Jzj1j"
    b";5~Lu{g~I7Y90Hhwsfm#rplpGdi;x)3UvMgz#k=mtOluQ>bcHFeDSl4Fi+g4GQ&t^?EIvXdQ5W48^L65S{?+7o4!2jonD-DPrGMB"
    b"z!r+%K^{&TJ6&{giNq1<(e*MhPOjBmD%pg)cFLXbSSS|X+R<`geIXo3?9~*($r8k^_$jO9&tbGISI!i<vgyzw>$M+kG&YN)=`@J#"
    b"0}MC02&V2$Fbm?)ciED}<ui_QhfM$-+(k5BzZmvoIH$Z32r_ks6V7KYGc){dN4}t#SHxo;kiy|7)d1(*=AKi$ooj7CI{Id8X5jED"
    b"Wzq+T=~``xaThE+^wT9-NxM}tuB9+CE5>rwZ=EEkjhPih1PDq3pqn?q&sK9&kts#F`!HT$<W@GSAW+(QrP*Q-4q<8lF$kiAcE<I<"
    b"COOV5V%U+|B3oa^yd-x+q$W@^Q7W=$(TrJSt5>$N)3UEMix&B%oDtC}5LVuR%PhpEWWwBDwv;JC;aA*%0=SKpK1AU}n79-OjQqti"
    b"NwM<B2$`Ru9(FU2&MeXr3Q4GlK8QL}f{}#&j~46F%y7gT^7$Fx(M+uPwEG5#^zrL7aZ!OGkVcSPk;z%i6vwQd`-bLvK&EMayr}WL"
    b"aJM>;;ymoj!(snqFdUc*gwbHozRh4fiJRkemcU$&YrBmDGUQC+hmapuif-I;E1%P8idCU3ea-AzDV&!hRb$jsi=hfjk`vs_*+g$S"
    b"3N5No;VhMw7L-6R+cuf`$qbizL|%E}po|NJNiSQOW3U;rOzd19t)$o+7(E)Z=ZeH@!MI&8wX0g8j`E#oTcMS9$s>sd{lJ(4dKmOf"
    b"4MAB}w8TaR)Lz?u-|G)AJ11`Eedpx-O!!Kloe$l^?+#D8Zs+juvfmkYS5A(W2;Py2;M3k@O(0f5L5md<?<Kf)dJB(mGPWoy?WgX7"
    b"*;3rWXCOq$80yX@;SG?CW?o6CPDsR53T>hJs+JIAFd}*W)O+4>l>(2qtqb_0;BfPl8wg)lfzO+j?095TU~MdwZi>von{kygy=k!~"
    b"XV23kDdGKKxwxYR&kT!OjZ?@m0Qx+b_9dA>T8B`48r@uYG4M;Jcf->Y{+e3p_EC?8>Ra>!oKH3HDrAyy#uAPJkBTFpwV1||<7Pcp"
    b"S7xAGXYVP5Ti3t!;y9QjnOviUHry;qQE0`W+Tfg<d;~1K8$r+DTLoRx<0Qiec{k*h<=I6_3iap~IzcuDC_oStW<2mYGJkeXU805B"
    b"!a@{OJtx8$ZOEyFc9!uJE#l|64AtfA&r37_LNKO|Rz^tZcQw;138v_Fkfy8(XJuMSY$<BW^%)aNb3j(LJrEU;Lny?SvR0@%34$@z"
    b"Rq>{li^<j=bI0>3u--PM+R^3)OS1__BG@)+TgUN)E>=pS4H^R3LA5!|oW*&@O2xB*3l&Gpd8uBeK(yo@A+U)@E<+E?a4IfLeo6>b"
    b"L<dsK7B-P7OFb|0LpX!|G0sHp@|KGz4ij`rL{Dc-n-awL!7@($Q6zW~k4TH}a*!pGxp*=LslfB}jSMvNTEUfZA34d#G=xJGW*a5}"
    b"4fOCt)k&2Yqc}lROcf8Reg4bU*%>@(|7c&rsJ1#Fm66aSJfgQo!OXwiuAzTss-XW#qrDm6@RJC!_{|iK!X)kxU4}Da9?f(G(L^NU"
    b"GWSzF<zQ{HJZ@!N^s=$L;7K~=+MJr(ik(V{Bg?}ptiLYh5%sr<3Qk&ayu7kSyq_(g*uf&Ha#)}xOehMzFryeD2zOXC`hg<j7Z=cz"
    b"QRZ}L`XGwB@bK_ZMY+UBwoWu>{4N*9;WbA^2dU<WZExRkK%>dS_I-T|MfD)rw#`N0stN2-=*u5ubR=6!sIuc5xMKH%aTp5&5OOCK"
    b"8%_9F%6+I2axr}r=~yf*9o@7m=*-r8iq}S>Mj3CBu+Szk8$SLr{rC$Wb2kBIlxCN^`)Inn3unRd(E?OQr(fQeX+MK}@Bz`fk(6Dr"
    b"f0D9`4Ll8QJpYN@WOcfqAp!=;s8ICB-q}(2TR{s9Dt%?rCg8+Mgg|I{E-^{8iqzEO^)xG$uVv?Dw|UJXR046w`6l3^fBqKlVAwYh"
    b"Er4buHGE-7Dvq9nlF$-cHU*v&7oD;m2GggiJh*s?iT!h31me0V*d)>PJ^+@4OGskOzp9i+GAWfsm{58KvN!a$RL)Ul(Z;qSd}>uh"
    b"3KCHcy8s*S4)f6!7v{-P2Nlpuz!6m-dk_%;d**m!u8G;!{0Z<$XOO!g4~zwh;tZ^)OtA*EIx_a4jMlmO=vRYGIRH7HRF9MO&6gns"
    b"Gwo;^rz@MIDTpfQasSN0FMnE#bhE>WKMO2!JVe?urud}Z5~vz7322R?Xwl~)Y%IFaa@f~JWO*F>)slXLNn~M6SyaG0X))~+3ihkQ"
    b"!BP$ja{}8|J+*Sw#+V7=XJ2pZWhvsT0jtCP&P3q^Vite=g`WVwL(0OGo=u|ZnApuC5}=i+-hIH`#(OJ~!9#Fcy3q$sTEI)dwuHK!"
    b"GCe%89T2NR-@?pxQj<O7IPj{~s&y36+`uV(uYzf+O(<NCMaXFcgiYwrA`a_28CU3a6nileURe|dlHm6ewAjYPOWfCTg@T=9(2lBX"
    b"YfFpdQC-~4#grLYh=^~BlImnktP-|rKS;UNJdY+Kop-vq(l--0g>Eyp;RrQ(n)xMojnf$E3{!-;4vEDtsZnwwDOdqfjt=wblOcaW"
    b"Jz@+5MOAe((hC$@BDMRVl`v!k(NIc*USOni@=p(DOKTK>9L?E!k+s<(D+f%%r>UaYM`{to!bt!`63i9+1x8FiAHM6Iy#<ao=A6I4"
    b"i;=Y#>_idOei6tlXk<esk^o~c5g7{$g!C%FI;X@>d}R)(h$ZQe0{#buW+g_eEX2HvXc(jvs?sUYEls@<#!m-H2o77iHA)nF&KBD?"
    b")InxVFDVL&v*gTxGL3*~4=a??L|qstU;t|r#2IiUy^acy*O6d3-AEP^KTRR=ZvaLBPP=E9?%V$P<puiaUQyMO{hluOVS8fCa;SQx"
    b"@S`hVo?ILwXG&%O?sQIqc?TFK{Chs3pZhzf@BV^c8uClMCBE$AUrlp$hCCyQixRMq9tG%H1uf+(dN;ni7+qj!ndxBeVTGspXdb&h"
    b"CQ|@de${H#>gxM$ZC`aT)2y)dp*HcdiCc4ab^yQO{afw*P3FB0=Z#iwQ~;-M-2nH*t%z?$VBV@?H`!v`ihMm<2jvi?^|{s|AAh^*"
    b"x3dTTIeX@Oo}@SO`t7`2%)?d_{|xXziwV(fn0wgN+oywX@z+^*fPdZ&dma4y{%~NIuSF9jdjK7n;`WQ?i)t35ntQc5o&@tLp}fss"
    b";i-;PN5l67w>u#C7lRAi96$%vca}r3Dq%kp3~d1Cv&_n?F3oT8@)3&2FIjAZ!tbiGgC5<q+P7(c8|dbWwjBC+fp!;;wKGHJ-$L3h"
    b"Q60a_E#y?yUa865(-2?IDZ+@+D+05Kuv>7x)6xN#3g?9j4_6?^d#-egiOu2oqg_m0ScsqKnd_kQsnOKd#mR|v5eHj`k(Urw%~8}5"
    b"Kky=@xCWj8X%+ajvJTG9(V>O4-e4kF+Z+2XIea|euXo|iE&e?P;gS*XB%&9W(?tw22mCOBQB;)_+GKv?6@Wt^+QOYvj)=mgbDFjJ"
    b"wzIc4mt@hN-?{jZ@DYwFnA0VJgf(D1#BUAtt*O54sBf*uOs^Yz&G~k-Rx?_`htIZR!h!7*Ztv{2LLCl1EQVu^qES(g>3N1yaD_Wb"
    b"EF4#Ueaof*R`Z~NKX>X5hEgCT-fOC_PECFV)|I~I;Wsq+jU4=X>tO%)Yj60iYHRVR+9J>H{@XX|`*(+<!?@WbGI;d9mjOaW-W~Pv"
    b"isFU{#P}|BZ^!XU5+p0V?`JCA$Jt66UGY5<L<<pAzN9lSnW~`(Na}dbQNn2znL4_%6;<J<*r7Z5vbRs8IK<RVaa9!OCxYN)4i>Bd"
    b"jN)xHmfcc6PM6a~IF|v|=zLj@D7p*z1?0fsEw}(8zrF*O@GlqwiGmTo2Tl>7(f4<+>A*Oo`<wz`-jp)uAp0m_@{^TwPo#{pxa20D"
    b"tm!OaX$SJ0{3d69>urqTLh(BvV;ApFGmG$svJYA?k2klA8BOen9=ZIeU^%*~mLE-{SgWFbzX2)X1Akfa7Q*{SnwKY!{`Lc23J*2L"
    b"#7TV@;7N+#zPUxaB5ewcgg4n)I9^Vt7HlS9GL}TGC@TEoaorB!L;D?2X(na2K%kwqHK>*MgYV7`t<e+apHVH{CvN&=)v15P;Vd|C"
    b"!+VUqgORQ2nR_4l>hw>?+*yvp2=^OG64@~yfw-6mMuLv4C2N1QE;w1rJb3Wt7WxBk%Y~(C2|Qjm@Y84(DME!xxOKzCgBlN0$u4?0"
    b"2%TkY>O>`2;4VlCiOTr^vlQD=GS=F|MWF3UH<VfWeRyQOIgu9zM8f^CtNj!}8VU0`^rr!TGN=LMY8;?%4oD*NrI@Eh<f>niHDwoD"
    b"+Gx-%4N3>a3N(dJ#0aqrMSRPYQd%Qn)r2TTc5EW8xV{I@K>B%$5>V%jRU&h%U|P=3+Gz;D;PfD#c#h$@nXuq~T|y7!$#O^<!*~>V"
    b"G0kruaEY29%*oy*hXa_FcLubY3aOdsysxX)I`13m`v5Z(O+{4042rz<?(RJ6K1`Nm6k^}tZ-M{Wk{}AE1*agIO%qx2y8Pn$#fziv"
    b"ap&@6=pLS*9rxa%tsnu=<ii6jo=Ry4=q4m2t^=!%B8iZ%<gbzTi-8Hr397a#N<b37M#e8g;L$-SUYon4bIS)7*3?;Hc!C{C`CNb`"
    b";ApHVK1^9b^@~_G^@|v<w7TSJ_<efx@NbjuA6T;U+9p0wc~qF(a7EmtX(JNtc&Lmk`2EFC$|~U<9BHS)Y`MbHF&kY&7>$U#d2`J("
    b"1_Pu9E(}cMFXM!?$(e{Tn5WFuUaBs|(L<8AU*(IC(#=)vTBKAYr4nUN)wCMd%A=KgWLVFpTb8yqY`D8COiF-X7#x1fK)gz!T|?<>"
    b"&DIuh3Dv#1&cXmxWC$Eg-r@$HUg@**lJ2<haan8NF1nX?bEBut8Zf84r2l-4K=hW<hDdQGqpsj&q-_D?Rl)lQ(n!I9fem93RbVE2"
    b"!q_6?qo^F0+OSEJ2q3Ozq8s=FD2gzerBKAAR^#Qu;xpr=P?HH;Xf)UE+gbz}J{YpgQHT(QZZquScG~Hk5dr|o%i#gf<+V&fh99A5"
    b"Bh(R7p)eyi1*;GXv6=wEGT}YGG_d5Ap*2Ydit7IOR}8aY-)V!&7nPfOZJ~nwt&O*2qprMYCe^^ppE#3f<bpf5#<8n~^ia5<nmUxK"
    b"IM<n-;*BYCX+5`2C7Wj6)>Z}MxfU#owl3%i_3W|~yIig&qWOu=E@RQi4HH%)l#uGJ7<&PI*?h;CKI87QYxg0XjZGzY5lMmevEZ}I"
    b"Yql;z96U>mbm&BFOxO|(hY&NUCXp*uIB)Br>+3NJG!!oceHYG3SnkeyBpttOiRxjPm#mFDkLC(Sl8^0H80m?a-hT&YI$IpXm@{`i"
    b"zbo;#84TH<+*COFU@%T?Ay3bbx+hy?42dkQC3$c39U5E1?qFzLbcR6n&nngoZw%15X_{IiaAZDd75M<GVPV!I6o4GI+ZNVlqGh~$"
    b"hMus!A#+S*Smfk5kCA=R`hEtW5YqQEXJ_a8nN7%nKDiIDYPaxTLz?UnCx#XR5_l>T2uwsbL%l$%zrlb%Vq&G1CR0#oYZwsf9*p-="
    b"8zJ5kpRX5Cj6c6;_FgZLGW=X(<i!*KspK?Cl;nRfSfTcSe*=^1G-~t@{id1UsaQ>2kAWX3O10p>dJ3w6Md>I0YVD|onw&_`kv?t0"
    b"m_emh&91=RJ^6XuMe);p7(8hAu=6NUc$?gY6S~3{XlZS4TMc@Hyx>zBuT^(d$5)T(tB1^ODjBkf<<CW1B7~|~fchisJ<RLXBR1Ns"
    b"UFXUHAkJ#~gh@^J*^r?0h#3HC9J~f|p<1$|r3TDTeLoj9GT$uVZbki5)GTHu;8vR)JVtmvKf)u&ah`?m@RgGm`7zVLBZrQ_m^%)p"
    b"mr`TcgHF{O`zwZEHnT^#)53q6MWcWj6QgJ}#3=UFDCz|ZBkGkNx3~9UXFu^D!jbLmR{7<Mft$T*k<t$T*{c;6FZQy{1FFLeVwBLj"
    b"W3CYedeJbfAQTtkzSG#D!2rUDF_aO}_HbbIg#x89Bc03t1^oaJct~JR?$@?oFe~XGpmhxHxkDSPzF&d1)o;gXz{ZBB)|T~HHp=Dw"
    b"Rtafd;)bArW`r;=0n1kGvFs3>W;PI6VPKoI-*wUo0tspr_63dsfm{2nbYEtB*QB4%?#B{RJ;Hovx4?}Wea#z9Sho_BE2MD<-N|n+"
    b"<l7!4jwg?lLW{b$UsHtS`TbjRutW7dCfmFv5N)v4Jpj>UtO1IR6ND&QFP<gX0&2sFuwRXq?8sh$tA3^*tzF#Qm_v52k@K&nQ!Ec+"
    b";-O^`)~<=0O`t}Nz48^6&r?|ti*dw&dRtbESSSD>f)-H68?E@w^TkJ6@zMI?Waf(JZhlOt0b;rh%dihnxM1O?Mb?sNdkp2MBDa-a"
    b"pc}pP&2yzkdg;-+(ujn}+u(9P6~_uxi^MZiYGJ-VgkImND4qwWt6tCdBt?)oJE1&|%%jnB(~j&?zK{N`H=6}$<w;vR_dZ(Ok}X|*"
    b"&yhfg9P{P?wAG(Fg3vbiiuQ?Y3Ufyu&?@4{xPcXjW!9=6&}!a%S}o^*xsY|W?(VOEVY;q}FR$zASBFAC@M0Kski!DB=P7%JeHPYa"
    b"tet#=J`0z<(&9sP_+gbd_9sNLUxbTkP*O?a{`S{@mX6bVWUi<uvBH-k$0i1z;&3Q-Rv-$ZyI>JNm24o@wa5LPTDAlrG0G}%ejt0Y"
    b"w_7U|<d$(z8r`&yI{mLR@A=vZy^BlstK*1nIq<^fCJL-eOy*v%<z&P85*8xk%dX{vC}k^<wOd>1g0r(GMWe!a^=N9Wq6M#bpL$6r"
    b"#9K#y31;j^W)xNPUl`3^xva7W;hGXG%NLZuZ~&OgZ8Z#4f-Q0j%cN%hqX1a{z{R|{#X>Q<X9fjQ@dBs-PQ{;>!7`}+3IEMbhC7XJ"
    b"+}kigt5`J5yUxD$k_Fp%7k5(lx3lu4;5~wefdG&IO^S;b&mAqp>DawlhS~0oV2)jHIxX2>ejPkrpf~tewus>3l70m+wr#)8ZU+pu"
    b"7x@v?`{vXI(Y`zEy5IE9j?TZ4wZ{R_`{*fC&zqovvn695yYuDU-1YFPrm$c=Er~9|*}27xPlVMjUTS&M+~o5upnF%a8(cVy##D10"
    b"MA?_<)?xR~j?eL$Op+P)m+)^xOs2qTW<UO7ePLZ3zOj7FL1`UWZ^Ff7IeR2Z^aTY{!Z%Rtz`D3Rxqv;)4&AR$vomTm`R2USKXNbn"
    b"=jbueewkRu-{`*pZd>|=ci;Dpx@U*oHmO)BTp+aUKl#%j!8B8pg>OpvpQ71pnV_A1$$($cpl3-6_3E2W{|tM@NtQ&iE6#O=2n1up"
    b"fu5b8S>10x{(N{j?7TVY3S)5g&-p?+9brU3t9x=RN%Ay=x$%~YX0M$UQAb3yIslq~WT_l4us|vY%th}!4X(`rG(-Tviq&%tEs?Bd"
    b"8+8$w{>H-eHzFKhj`AB_fZ8>YQUfo4m$MM|J`M4}61ghc7|^t04c`rR8#@j7<-o6t!_)d+3*R+8=mRBrz#l$L4PLVkE_&8rxLX6Z"
    b"K3R_FUVBY1)GhZk^1UhM`V+oL%fNa!99|3nDy_^tuKpyH=^Oip73&A@&I=QEz&1R$3Yyu0Q6Z*BXy&+p;tL!u06%WQo74TTt@~OP"
    b"<UA0Fz78XJeuste#{ABk{dwu3^TKEv@i$wK9YKm>p`m7X1T^%2T!?5w$lp(H+Hd;3x9^4(>mk4k)V4jt1Z;S9{p!^R82?R@zeofY"
    b"<Ah-AP}>X|PG)|3Wshz!1PL@Txmg|4W&+1_+c>1LbFw>StsC0NM$5$_nq`NE3`+%8X*$KL1nSB~=M47i8*QM4qj|&d%;5-d9D%iM"
    b"fF0dDJ1&b4daQz)V1QtM-e~Q#S`>PS-r<2L-#y$u6Nf1dreQE?qooD1HKTDGmXDRiZ5utyoprVIvy7{6kMQCi9Xh=6V;jW>`0~`="
    b"H>X;jY8n2KeQ42N<U{osRe<s?B+Hs{!Rj2ZcP8O<+P2YTiJEkpqRA2}Z1y$6NVBg4XD9{WsU$;3--))3#zNUGC-#C^Q+e9hsA{cP"
    b"atDa%U|1e-(>S#c&wzT<IXko{7Do5P0!H}XEIO;+^oGZmXW!Bp1?;kN(3U*(BhJBo@rs>Z4!cJibY~8exnha{*G5j@?8%8nJpfJg"
    b"u3255H#VTqCRXioC@40CjR(-5E;}c^<KD-gt<%o%<InwG_r%V&3cKUH-#L5REf``R8TZv_#c%}%Qa7RqHeNBJ(e{=@l(<ya(p8Dd"
    b">yfXOU1339L}lpP|MP$Rm;Y#4hwsjNgI-^)rR2h3Wg>LGz;mLU!$i><YgDpFf4-@|{qO%#!<O!ub<%r#mTijtE7!KQ_k2^B5R>96"
    b"S*4Ti;qbEGEoa)1EdItV5u>Otm1<3{R;KJa!27viRm6t+-t68>xRFEpUZNLpW`yI#ZQH4%gFhW+sJ>EYvYI*?pIfLo#oCKo;D%=y"
    b"kS{BT>it+bfJViL7Nb?<FiCkxB4uU-tQXd9;Ee?TN0{3OqOjo@a-V3qK#YMMx-)WG4fOR9lU3M5Mir}VVvd+)`{MkYZr?gTK9<<B"
    b"h;DAC0ZR#=&_$vct(``r>EuKotsBqL_Q?a2WYt|kpcS5XE)Ory^j(W*pFw0d>vT$kF?gjn7opc0P8L68kMh)2AV-ekWV?LaJABuJ"
    b"Nj`kn>A(H>Gt}D?T`sQ#x}y<I;BPlLnW0oMWo*e~xwVFnKy5UI1_o8=fc{PJs2L)1xBtN<UvJWCh=an}Yu0!6?e*l+$u^CF{e!~Q"
    b"=FZSz{PE{uw|6!a>)h9l(v`rTLorm$tZr2t`zW6Y>FIz3wWE(epLY6vT0Ypsd>*cXylNuqS>(cd?lqn1%!Byj|Ai{5gw0vW6hId("
    b"xHpVUt3Vg=1*+^g^loNRvIzZT10>T*KZ9(rTDz-|O@o3IsB<~!0$bJZUciiZGjs^&bnY!N;mXFiwi3&;4G$<5z6=b!2<Du04IBOa"
    b"o1>77dV`#R`|sG|Y5#o}<YSIfCtIal=TGikd>=HN-@nc7w-@LAp*8Gx(k6pPbWx|Jq(Hg9rPXmTTHX|HnatuIwlR++hAOYs#HOz4"
    b"F#(g+TSseS9Z$Vx7T)x`ov%T5P`DNF@Kc5GC(OZ4b`G@QoA;8L9xO2b(0eatW39HG?Wk6XGCgy(E`BvTkFo)P4KYq(yP&=7`O3UU"
    b"UE)&Bt2Z3SHq;R??LoZI#AhMCukYa};YF@8Dr!simwnO;d_~ra6vvCga38E%mQq=xjea1s*w2wgE~rz)QA7@9fcdCz;J6VPDLFF="
    b"9HHJ6!^}%YI|Y&v)-9N=XS$M;ViwU{?*T$7;`O0e0r7t-X7d#{G>2{R@#jN0H?6box%C$Q6TTXVI)!5U^C|#>+UX9^vd#MVzu}dd"
    b"*z3)MhSh4)Lw2X$U(Iu6fOCL<T_jO6VUL7Y86$lQ^`SyMfmWX7JPX7TlyBryL%-Cl?d-R5>RmSLGqebdDCP=hr^~n$(Etf4g+t~b"
    b"I>7lY;m&f}5~B|4s=XN;(O3^n)S99`V+GQIS{?ZlC9bRmhg64bP4<*_LSP9lFY!IRuzZ?XM_o38<cFx(KDs2Xt#|gmH$*n=xy8^W"
    b"0MX~MGufp`i$be$2**S;^%7>;rB-9pNols4Vp<S4)V%E19jCr-UPPo+-=iDQ!Ua>a)x?C!JYSk5_v<7}C77C1lb?zedz^QPjYrDI"
    b"UjkDDF3neQF~0y=B@XW>?JN!u7cZJjLO%?qQ>Yhm8kpIAxcK->)f&cLC~igY24$Q47Y`_|;h&e@l(hBL6=PPMdc{HuZ(w{Banyu9"
    b"SfiX~PSUhJG%d{Crei!69(B8525^uER%5S8B&pQ|in##heOsqes5PDl?6o&tFT1`|-EB0j5AXg0(02B#t(pa2OB~I(yqcrYdz{xn"
    b"re(u%u*n&eYUd;+Z0NQx2&PD~<sG1BM^Ys*AoJY2!AQ;=HMbDM63R+$=XX2I23`ui`}ohp?z$5tzrNX1m?Ffd=RGwj_!_6>?6S7r"
    b"sVEhGvYdS&uMQ#L$(gAcFwOHadxhkWU5{I39W6YNo4RlV)*G6--{{<Ph%~{%yFlYc=yPf4Kv;v+Eb7}cN^~qU`gh#_(Pozb0=Z7R"
    b"XO{zULo2cC{L(r-Kl=EePYAi{8zYxf#Hmtr>S>q=Ztn!XjiN`<ykI62H(jsS$IjT`rZ*xM2|1h?429#gc6at!B7t}Mh1KU1`fPY`"
    b"6e(5ZC6;-!wGp@i{6Ir@zE(>XPZ*^gi2bICO<36EF=9;gB66aZU_HyevX+o7j-n;VNLzg2xK&T>K&a%H-ulzL8AcA!mjVd})a$P@"
    b"fQmqvIQzH%^uJht`%nMHntAu(%@RZwaj;nOERL4<afp%WD6AZDiy3}6kGy0uy5gu;?f%cu?*EFu`EU$t?SA~(zxC#LDU0!j<<kr6"
    b"4zIf9&*L3&SFRqk@QQq0-?Xy|?RY%khMvDmQW8_jtk+vQeHM_Oxz$9c0{s%esJ8n2B6Fs|GmaHmwMe>><yVSWtyS!osEC(Az$2e^"
    b"POPK9{q<iu@a4O~TEewP&Jx-U4R)9I7p(OZttoCYIv#kkMzfI>x1cmRoP5IEQ29^Vwg?bThnqkU+#&ML5>kQE!v5SJ2lZexYPdqP"
    b"ktKvo9XEiNCx-iFg|++4wZcY-C}sjFz1#LUOem*>Ik6x`MDj{`K;K7Rtc_dRLS*KsN?t+*kTzuKGSD_xO00&FT8ch#S7g`Iz9qq8"
    b"b^V2R<EAjAv5s;6dHeqEc(P_385qLAOM_8(A+Q=ix8FbSn-Karu6=d&^RLai!){00CKJrRv5DS_3qG&OFSzSwn!^AvmPyrdwmO$b"
    b"f|Q@4wG%K>;^*<n$Nzlz4y2-Ot9v%=fBYHs{U3imeAl^nUU2&~m5}TaCKP(#?GJkAXKU}<H1ilV<>HAVuL2D6nIvh70%~c2;RV}h"
    b"tR0}4Ty+*bU<$ECJi(tO`{lcXm!}6W2YT<&^w+-nk?Q_*ZC(9H;NjbkqJf{jpV`^Lq(-nZt(@j>D*}P%ilVzD8ut}ARA<a;bI-1}"
    b"8d&jqgIy@dj<79Tjk8P}F+3;{D>1DaX$fb6NG@ur+}=k0aqvjhx9UD10Eg4Jt9IFNmB-0YkiN2Zc8Z3tfyGpHa7+WrQe?E<oobN<"
    b"qb!{S0gqr4`jjWg3b{Ckkt;3F+~5(-J40po2EQ?|m+*kDSaeZ>C9_`3WN@g+2OP%&j`j8u)gnI%Kvmbp2*j@Y6FeiBKN<FfIZNP-"
    b"MHt1=f`viKqP*axK|Hx|0KHmcNr5UGZDI_A32_Ke6PxR*QnQD8V`snV+r`~dRuSv05YnC*y0f!YFh5nd#<JU9tG?r`>}IjCgnp5o"
    b"?Iqoa56(e69d^%<vaNz`UY&2!W8iyeIgD+E?%_Igb6?@b3H27ELA*Qfr@d0e$U{<IjaP5I>B0rhE{SGqAiX&`|I;PN+;o8_Q)em|"
    b"bH5n4bj47~Lo-ehZH#qx7ujnX#vA@~Yw+FK@EuHD?@yQA6$9CzEi{vud+{O!0=cG1w6_qZz!#nVu-837Be6r^-Uq+F?F3WEVbabu"
    b"4O7Cz&f&0koT3m;Z&9``fm2kas|+DJZ=ac-HLZ6~j<?@+zoj^0>&9!2EkqL69SmI+hyUx|+0kHKJ7*Rd7wE9F-mXRk!_Wg*6#U(}"
    b"9KHjlg={1<r*vxXk=?1t^%y23=;5WB$~#s}FeI%o1;8TctE3U@!U7qB9b!(Z1hYno6UEl9vF(iO?OlRia<<xIf=_!nHg3q}Q+9#K"
    b"kr8cER?;76Mv>%cj*WBrKMgG{pihP-TphG_uB{aWgH|pNRAG-*ut#KQB!L8Fqk8V5KeL1|LnIBtDYv#yQr)f=OW3XOQX$P*6$WP`"
    b"3Z;|Zw&|#3prOcimoG7ogZnUAifn>~E?fo7Vo|YnE*1~EzYFlI6O|idB^X~6jKA;&daLDIO@ThF*nL?WL0HDjr3il3B>9#-sN_3Z"
    b"Dd?h{giq|IG7P=|YIFGU=c6tex+!bx0))jZmz()Fsw$d;3j3!_fRJ*64AQ>gey1R`M6kX{ok8dE$6x%9zl`zX4XDq;TgHa_OMd<&"
    b"W*0jOuE&sKlq>y;<tXQNm>z42H*IlPso%2COf>(|rrS@D5q<lBO)hLE#0PYHg@aQQU!l$kUxK=0|Fjw~?-eE#Yf2Swob}kq?2kCG"
    b"N;(@<rX92rCpC{Z0D}5lL?q+(_W;BjK&B<38E5wX_zPY3jy*VLrkLPyhE89dL5hDgA@W|hh<fXm%9$i0nVg4=VZW#Iqayc(cClHK"
    b"|Ji4sokZT)!qjsjqYklsZ#WMJ%7%;tn33b*Hkyjj3(r9n#tA=09v1wt*E1zu!d~3h_a*CDdM4eJ_@ixU5+<$E`GC^xRIK+XIEwFS"
    b"_H9b@0%eQk>{L4C7_T%V<ogC}%rYU@PT~Q8Qvo35qLo|WP>rFP=1cRj<~)t(bDG||xR`X3Hdyo(MW6SU{_o^Z{hJ)oSMK-%Yi}ur"
    b"6dyzB3X}ek0328i^jP#0YmWc~3z?Zoq+CkiOd(5GtM*v0)%J?rMWx5A^ou<_KfO5VBD)B+&=Iv-g)ckD$HyY1FF+M8#pq(|En(-("
    b"nAlLlOaITyFj?!XDMfxxi5Uk!L`%NZ!1N!|`UL%O<M`u$TVPUGpa4q{OR-1I{Z=cdfc$$nR~Lq~D==Hk6P!VSS-N1G0&XCiwx#F8"
    b"zBv2>R?VAzu>5I&G0nn-L1bd@K`IGN<4+2UMheexUdky8pjrV<*envlid7=wA=ZG-mF0XMhj#`ilAS2|EJrGZ-W0ltno_`gk>C*?"
    b"K(lm=7`Y>Bk6FQqCkGRgrKGWBFX8uX@F>&6SFE6VQ!T&~{KypYtn-AH(Q2-o?WR(_5KT+8`Evz;lK8t(2LWqoTTH{78DMp^<m8mf"
    b"`&b;$lujOyob8D$kwVVS9S|w#O-}-29e?vVuo9i*q*Mys@(Yow^S*O7w9L(+X`bXPuiuebXN3ZpFRM&L+$%VlD5>)%nvOi}WJihv"
    b"Acp>OrrXf5v034U$w{Sa6?Mh*njF??IoZVlFwDn`4MZ&O-Xrk=_G}WY??L`B(>H;5x@J|eD~L}eTY8eLRtgA>fb}}B8?~*uU#xlD"
    b"fZnGh+HfZM{|Ft>jEQr;#&|A!)9Lb#14?Mf@u`bq?#NF>o0J|v=P+|&l887UCL*oU5v`LxbJSk%KdGfMr%f>$QP0G_IY?=Np%`nw"
    b"r0kugH5#xCITM64<)I4+=bFiqbMx_EwLTq4-JH=8lbHS;WuJ@#(`JgU-+<9fUUUK{G|Ah@iNc8@Y`$jCVRh!#q@djuvSq<LOz;^8"
    b"l%x|d`c5382{4sDtLfu_1Vc<8j8T!s)<5(PKcOf2&BrYwM}0%thA~x0d>76_bl|b*{22q1Ji}QjcQlJ@fBXe7XU5f6UcMBtYwJ+!"
    b"IrMrS#j>tre|H=s$2Ey#AO}zcAB|i-bBLuWjOpt*#2_<OjC$qW0|k?>MRbxjYw9WdL_4*tqLFflAQ{^te@<CqijbIqI0yU>T07d+"
    b"9})`kjxFImaMHdi*+T;O4})_W;wvswzRvOQvU^1###eLIe6=m*1w<4|O2o=_ewkCx;KM6>gkkR7G&yoxH`^$zArc#Kfaq)4rm^})"
    b"J<@=rDVix2EqhPk98|~4yLnP#;OM4?%1*TIhS>x;+4T}X421<L#=ZX@XBPS#jl<bZ+g>gvTYE*CDNRNms<jMeA`B85WbzSbCdkIm"
    b"8V$_GS{KG6YI7B*t@fAU4Z7Lp`or4$&HRoMUZ@8;ffkassU9L-1VIg^R_VA^Ucc4y(j8|)=CR;pxghOCKvj)WtU={Mc6Q!-1cIhJ"
    b"CpmKFYBJavMUS|rpMqo-VQQj9u#BbZ6!&7h%39g(0T%&$7>u8L&~DeNFm9{VnR_rDTTZoBhJ~3g!^FCHy69Q|LAMRkAsq&Apm4*>"
    b"WMRP>Y$3rC0jxN$9AfmxU(k98<4IL0`!}4Nc*AS?m@tlgXNp8fbFQ-!=Y~9vjONVb$1!6XilX9bL1ZwVTK9=uBRFpsAO8);Z9%Ci"
    b"><j(+fe}H&0Su|%-b|&LVPGg;UP)$LKsV3>%bf)gWqubU@~OK)30tX%;k9YZxj~on`d^9{lifcn4+BgDvi2xAyp6&nBvw764_{j5"
    b"u|zjHqbT+kD9C@Z>z8p%9P3T-NihnI{A!>4AyZb;Ix<31@HmWBQ-aByGc_oSLn-usV^d-W0#gXMRnn$Kv;Z^w8(TP)3KN`qG+}s+"
    b"f!o3f?7qON-Ug5I_=VQs*KcfXh!?9El~4pxOc?O1?9p9(Y%}W9y@14_^d!t7uvAzVXc9Y%1<)p1H41`<>Btc*aGBDQ1E%8(Ya9i9"
    b"&n5^l89;PS4aMSGeywEV3Sknn`4VTZVjeW*XO$5`*5!zavSXPoB2*G%B%d>3$Iioo0scznZsmS91ytVKr`)V+6R9Aci@<Qen3m9;"
    b"lDZ2lXEwC4T{AnYcc|~9Pe7kv&-tM#tjS?z56w9lw2@lX#aMvWSJr9gTle@I_sw_1?qHSfGL@4{6xj+-F)vBz)_NM=0TXBKS*Kx?"
    b"SuYtDb`IwPpgm_K$rPDQBAr!5izmeWDoJN9@k3!SrmaBW3fQ~s^$+q@^YkcMS3_L~x$*riAiy*nRr#4{4avqhya9sptZuw}arh@O"
    b"WSk>JXJjpN==6oSk!jnnar9R<H)vn4YC!HMXkbup5pZDo=5eqDArv;wd<iTqwq9>h$ky%DFW2zOP4b%KQo6DgOEI}$2Tz~I;^H2X"
    b"<JNfG*99DIh63_2EAbU=ycZsZ-lpqvJ=t3p*FVKD#s|4S9J5i``u(9w{<?i4Pi&#)KNi7uljWSE*aCC-@n4_WGjs0=X9%xPRbN)_"
    b"9>z>4o55WHWHt6;1b8viq!bZ={?JyBQ?%T0uqS~eY?epC+;0F0C_^YPmA?Qt$*NCs91j*&`YTH`CUOq04qB8*ZA97czJILMzkjT^"
    b"Y*fw4fw!&WZ|aWY0^+&6s|sTJBW15hN+b9j7kN#riK+~aw;(5NrP2~=pK~p=^U=VH7`<)+OlQ#M9=*Nnxx?ORx9<)PJ15;0P;=Md"
    b"%35@Nc^b$hdIqRQ4;3=49^NXQvI%?D?KPc|hbNuEpoeFra6iGT?B1L1w|s$Zy2Ti9H4&XEd&_Ye{I_ad#L-Rc-N9K;VWUy1!!QID"
    b"b(M|EvFcjwnAuc%_k=+e&u8-XIzaxzh<9*G-kPXFoLQ(Zt7h<3q@58M+Y}fJ2>E@@&Lg8+!F6lvSV(8vdgRO48zD=vzF>Pp>}YR@"
    b"8=qk1rdL~SpOtoJ6++=zg6Jbp$#HNW`hk7@+P1dUL(YvXU#+r>Dq4Dif7m~?u-z!W!*iK=Ku*?+3fIR9n&3wMB3LB$%aYzC3A`e$"
    b"?{!6ggU1D&<?DJNtg}ppk;0J+yg<G|3r3Cjh$p$g`k<0Zp=g|;V!3aGnIuf+5wn0ix*%<S3SuJtLIHIh0sT#Q^bBeGd(p=AG!Hd-"
    b"y#A@;^tEMgrO%V)WD-7#c-<S(z=<jQTR#$@&qM>CUH`Nto-k;5fLC^XlwGzKAOG6|Q#MLQLgIH~Z$b}+v5?mJLguuv@<asKCrlO{"
    b"6uqEbf!*ZIgfVCMMy753sHXp?f*xW@RjnT`S?jrgF-3ey!A!~l`4Q0eWF7&QA`AAnzy1qz>Pobu69@Lt1P+~G=I3t~@UuEaTAo|)"
    b"A^U$5)5WDa$#7ds<0zkA3H>DPZ#DpCjWn4-`N3i#v`cGO&rEP2avIFz2=DzhT__R@VOjz$mqy_NvjBK^ykdX*`Clos0c^{xs@GVF"
    b"6wUuYt}FGdYs>2XVOEy}En3jN6vGq%V;ClAls1MH@#gWz|C(6$q<B8CIO9xW$y;gS9LM2=R|uG4o}+^OS3m|e#-6r}v@aq<f6@&V"
    b"BwG3v6ibj%WIzb-k$9ndxC>3tp|Qzno3X1jUgs#TP|o}Yn)s;%_IIJ3Qe%fsNBS`jSbGn$*~|}I@=yJ=Q{7T<g}I}&c5Dl4M<so$"
    b"(^ZM#oRrhugy1Qg4%J!QyZ+Rpt-E?Cz`JDkzZPi=w`WQzHag6|f83qGo-IJ$Uw!6gH8O<8@T1{;DldTA!~egbB`d2XQj)N-+6Tl$"
    b"3UP8X1YxUJAqkjo7;BH>Or(IApIsk-$nq25gFMQE8>Davo|5wWMnoTJwtlgc-j=5-qV)J9WYrSZXpRn>_~R7oInecdAv5$q`*Z>!"
    b";0mgQD&h(tTBa;*mFzR`13y*MOPk)J8{D-P-uY6+R^A3?ZDs+x)*eK`TV)TPUo%OiI@1srm^puW9{LgLiC}g393&lzIQ4>}1Vak+"
    b"W;P!yOqyv`3#@g2Z|4KW(ITfKw#Visr`h`v&eBkDLw*x1bf-&E(B;bk=m+T)Q-59aef0tNq8mJh$pVODk;c(14@5a{OkpVLxu6Jj"
    b"6V2%$;BLQI0~ljk(3cDxnK|%KrAw0M2k+xUOjj8Cz(Z{%K^z)PzkraY3T*Dx9-I3+`64n`U=tH$H}-3}0&9{5%6`TkzzC!%d}gdF"
    b"LNvuEQl57M9)y;d1A|3v65Q>vjj0^cbT_L4WvM3LhKqO0Q966XN=nUB#p(eX_-GbL&+*bmFqet$hZiJOdwr&v=X;wC=Q5R{`$QZ%"
    b"+2b^dmKMl4Sshkx^+ji4wxfcmZ}l|NQN6JS-ZK&2rla-Yq122RRm@-|tWw4NZfBiSj6p-{2`RSmt+-xWbp|P8NssbRzS=87bSuRp"
    b"s+JA&MP28o!Yay@F#~i{11h!;t(HiKp+z`tHjAQ9nITc1MICLzJmDa&g&5NC#@wKyY+;lk6D{>niELj=Ztpp|NJGY$PmDjXZTMW{"
    b"Om4vp54Je@+h70B!n2EwL2Qu#4q2#R;oqh=JK}}em2vbiLsm4~7nrLgz!<%N1em}};z9mc$6Hn|U2v#tBN`Z1Qknrs0dH1dr6caA"
    b"p*!fQ!wnkYa<uL!%gBD0O!k1M@^4FYPqn^}XVD$|lPniejPmqmebYe<vsW~)g+6KR;+fi?9E>|}wglQb4lq0zo%TQCXtH`90}tfN"
    b"+No)fd?b%Zb$LirlO^;bM4mu%<hA?--hd`(TYy(@2_}P+$o%VaETq8oF~{k>7DjZG-L4qnXPyt7B}PdH!E{voQqeK~q6(=ks$ID9"
    b"#4<m`Hdiw0k%m@S@*#>ppiX2{JATR@Tb(Z#C1J~DM;MD;LI>fp(C9u5k+jz4J`bG|#8R9+!7ge<`4;a;ft*)|^sThORamrnNU#<j"
    b"dU$hSJ9a5ErYOzgn&l{Sqkp&!K~zUT`F?Xh<q-f2fgD6z9}e`%okb5`nB^L&E0Xowh=<Kp2OK9+S%A@<?D>kffWs})@(J8R<sPi("
    b"bE>^G^wp1_3Cl~N()<j8;gsk;e4nxH-e+a@{Q0c^@s}j<mY@A({fI?TkNqQ0T#+_d^zi>}?%S5zMv?{J=PNL0!UM7eNdzyFESrv{"
    b"C`w|R5@nL|rPVqJ5Clb7yqO?n$vqu$UiW=tBlZvGyzj%l&!5bfY-Uy!Pyh-bY4_||MRZ#NstQ$^Sy`D`d7+i6Cl*XDx>FdF1LXzh"
    b"w_x9tln?erg)xMzE+XAcPPnNW2@k{!C<%u~DwNDVRAv9D``AOb+MmtFd{T67=sxBS3;lETe4fWLgiV0KgJKN=auts8O0t}L6m9Ld"
    b"EF25I#$&LUIUyCO+;12|T#R^P8Y~Z6#pj{@+=ajQDH<kqM83dVouNp-GsFY2l<>*ifj_cDTG4Un($}rz5aBx<Oo40s5s_d3mNoPh"
    b"Nwd&=-{_oU5o0MeHJS6?*ILcffBg5r877J_oBaM$rjqzd2NMsDj{|325K_@T)x50L4efDZdrW&0b(LRfwbQ!f3dG{HRVJm7$k7-s"
    b"1Tppc*Y7?$w_+z*Mq`ox4@;&-^ZLbq@U+JxkMq^pLc85SFStt`Z-~*xD4xOArm@r4#HSinN|FvlvF52-Nc<;_VF6FY_-LA3{&y{O"
    b"n#$wl&U}V9CwrQ3P9`UH+0|wdcU6ddFDko*1_dG_hsp6wW}_Hw#vy+XoEMpm55c^aq5_dl4Pd+#L9<@y{1qU1lN&yT+$kccaPngG"
    b"wBv+(&W0&C<NmqPsr}(+Qaxe`3%t`PbIu+k&!LzkW7PF<q1@Ll>DTvV<*wYl#$>*XyNKF;C@s>YSfTpEimIZ0AR$F!>{7x~(qrbb"
    b"?4z5Q`W0?FA_1iK&;R%zB6NJ<`aFKYXAwS2o>&P@Hq0>U`J|d|lr~9DSCo+{DHa<l(pZFUkbas5i3ag_pv{JwTNJ7hyKV3uot5C_"
    b"#mrw`Cgc3JN_!?F>bspd*iBN9h$%O*A4FcZnLl8;*|NH$Yp^%{jNU21AeNo*iIn?<M3n$h6o1TDAVA)6JQr6aeG+p)!$kY-?y2gU"
    b"P61dFAMreb&yYuWI)FF2^om|XhVw=jW0o~#x^$-~?b6*o3JZa6ks(Fw676BE4IILmw@m?spJ22Sxhb;FQo4cKCDAht_m96XT?%l*"
    b"_&lKXh3gPJS6GXElba@`-ibfyl$#y~r-Jhzm8EGD^k*aj&6=9zq#8}VX0cQ0JKRpw0j`+Db{l;?g1E0jwxAW|7fA<-Bp}kKl7$bv"
    b"p5A6A><)apuV=v-f0E%9H&aZhgMr5bjhG`3DWC}3ROusmNt*uMh09_qs5$AB?jXomU?_%)KV!G6YsA^ean0fagi8jT%godAWAmD3"
    b"GbKl;Se%4Pto)HH$;j;1-Pi^VH{i$7C1*(j>35xxan@buhKNiE2I_gEN=qh%fS{E*Jj9Qv=K5Qdp-SnIaeW~>)0=(wN%#@KgWpNN"
    b"P3}7A)T*6q<c27nXp~20hvuY64<mjyNfRS}e&hgA__P63M3nTg5Ji1-vLjPG6Fyhybx4t-Qeq?SFQL5Br}X($G@=l*0RKx;heSHX"
    b"<oiIFWHpjf^>yM_)yVcrNsFD53xb-1DvL(7DbFn-BtIiOdLqGc^wB7)`Xak7?;3fDO8;W^6{oO3_ljJppb*6-w*LU2H?`NVv9*eV"
    b"awv|X+&ZSlf78U@3;a8;{gnnuAtJPg!uX}4_LFja{NV*?S=f&l9F<)Emiiyl|98xTyFB0ov*hLAd@Yv_b&y$DLOA``f~Hgc)#zl|"
    b"+_*Zau69V(II=zuALcVC6}OqeV$&JK$S!JoA<M{cdHmWu_+8U}quItad^xLAI1V{Bq)Fc?pVM=gB$g#I1eS`M+FtNLk+`cYUn&+E"
    b"WZ5lfCnvv$mGG!uE|tWaEtfN_1uMFunIKiMVMPFAo@-(}xg=jk|Gug}n?}YE89ADjlhUyYq{!ZcOh;eu%&D53USkezz*PaJtA%=;"
    b"bXA_>cF;v)p03OzXP{HYu#h{1{a}M8e1RfUPNSNC{?Gp-POeSB7*2o+1OFj&z<q*4!bUm#UHdH@kX#;e_@TUF-)y*N;E1bEJYM*Q"
    b"hQ&K~5XO}Kcg+-(OAR9yQy6S*589Ae=53S4SUe`tZmo--ZS<>=6{7mL)!wvkkBh~-@7|jIb=|k#mOPJ<rtNA{DV6V?AH~671z?sn"
    b"ZZ=!S#|q_)u!5o}w1f5Eqtb>j#)gPXaphpBBe4NFeNM*Xma>P+*H5BoHl^FbU9y!Boe(sbP+BEc1@E>oonpy785Aj`w~p*mTBlH1"
    b"0#{Pm%oL2pYu;=Jcs0XTl~xfpKq^#iq27pPqdKGnrP|Y?5&GO0+nqknp79sV-q&nfCc5CNb1;Smgmm+^HFp;nVr5Zz=BQ&q<V_6w"
    b"%!|YjK0+a)#W)gFSX)w3*spp5aBLW8KmiYF7F>3mxJg%MHOSC%jIl)a!k+x&@5_Zt;X4?)^Y^hE)**;rD-zg(39-OPOiTUXs&0Xj"
    b"O4V7b*1gc0SG`8(w23(e$w4}9A`pg5imsoJ@c(F^osXV<`UTZ1vUq0N`xUogv}&<Ph1b##C|VEhbNW7_M|-@E8S~Uw3ZLP;@aVwa"
    b"nR!7lQY+M=<S`8`w|v;cZSZV}+MD^jYA{S{xO|>_(|gU<LSK1pg2}DeEXe-=H{rgxGF&cZ<51m#l>$|>&%^Kj^F*E@y#?AhtEe)T"
    b"C9Ae5eZzH{nXVl7KsBzqJis<%2f1->=18cgv#(^+Z!y;~y~9g!3cduty}h;?xS@#y`HnqzDU%NEF8m*ja~<bkNt|Yv|4O#U+0snm"
    b"1Ih8f%TApFngG1)n4)v#R-a=$2Y}$Nnv1_=4iKV&QONI@`4{EPU8#3jz$l0=+By6eD`=tbz)^61g3cKB#6w`~9eaYH*1L1m!+=BG"
    b"X3SA_Ol}Y{p&*hi?H#e>F7-G}9({n{jZQs&J<f`>^80-}>>fRvpMK0TiQ{c7Rz`Ak&Q_Q+4)x=O?Krc=fTCEW7^5(Ouku5G1TZ(r"
    b"jLnR5G!H7x9faQm6U71vT*p^u7R_Qgz!B1<$jR){&B+Q7^N`>jiHT%(RrRF39pyVQdgwos5li|KYsTy@yJotsY!A>GJ=a%J7}HTT"
    b"Qc`89g-Ph{U=z7w$deyvqksJGB^|Le>hEZE-bhIeMortKQ7|dEu`;?RF3Bm;#hG}9se!q_Zn8N$tRy?#)dQcJI^H}|#8rGa60e+2"
    b"X9>Or0A0s@wE`wnHS^jFEt>_yd4-{Sf&+*05l{0@?3ZfHxQqVG#+umwIwqVYg2lFKD11f6ib>;%`{se?&&T$&<$x|5pLC?*|9iuC"
    b"@KwuqRK>6O368GBbcMJ{dCE97hdrm_!XKI?X<7o45zLAG!Y(M#ma_yw($C3F<uyhZHlI%@A`@L+;rE<;A7Vs4m()Ausj9#=^YPA)"
    b"?!togDUE6&BvR0#Nq9->s3Y4CU0dRJ<pQ|)E(uSzeDtB1`Di~5hk-YSmJT<OZ4c!7>(OjEqht^{N~T6VhZLn-)vvEFl>r#!pezQV"
    b"fA_x4W|LeI!|9UkX%ngH3R}G96TC6lIMw(E(hc>gRycm@h&srU2N<i0$%+hio99<GESDr#L&hJb$EOl;Z1kKS+-CCO@dDuVCM;qY"
    b"L87`EX8b2HX5&h$^?D6Za<$Wj*81mv{4ew;GPGohm=q5gG~48;fE{raZJ*`%WbR4u1^8U;`nuEp7@IDVtJtbpb5{?&`Py~i3jH3P"
    b"pxZDAmQH}Rp0wLNa!gX3>Ty&I_2%U{mkKx+I4)EMzYDxKx|&(pJ1mtSF23zoUhW+fF23=1`VN9f1<-5?=GAuLlxGGSc0t1C6_(0Q"
    b"I9;Mb?Tojp!xL=O{oVuKko@C6XX)9&t);NS$p+Jq*>B9^Hz;$!@1J)-fLvptQ>lq^<O?#Z#cFE7fZjM~9u*1&P1=l17(FV4tWA#1"
    b"SKi)l!jm)ZN(7T8XlBO&h&hG~p2Ot@ma78b7LvT5Z4I(}WVn<gGmIxbm3!Xqn(40V3dszsIN}z?01fTG@q#3xFv%<AU)2`_;0UZ%"
    b"%35ZH`I`OZZQ;(Kf6Y5%@o23|MfSLOw^1hL$l~zwmu^J;$k`8@&7SfXs%#`fEgmL9G=0)()ZSjVv7mZ3rnmFn5#XfZBb8lP$pBuD"
    b"BUz;C6|pvKL=oed)Yt(fW1TBX@byi6e&`HSL!;HMzipiUp`Zw>M&in!$i_-JE5@=O9gU#6)wz+E`xd3f+2CELxaAaGClhbRs*31$"
    b"x4Wg|lmuVVSq5G>NdIVo@X+`4KXIbL{G`$nOej&5llUW0vzB92h-0jCEDBX*06b=*IToj%C}#9~Ec%LEpMH}FjZ({`#brdMD1aZF"
    b"8m3h&T6l+t!Bf;kmrBeBx6)Frb<!sBh|COwliaLZVKx&c4%z%-pK@&CuQruLmI_Mxl!ZZS)lV~HTGpW|IJ^R!<jTpjsF+W|)ArWA"
    b"4V1d%0TOb`tgyoL5<X#@Ox-!9%zdO03l6DNv^d?wc?to}JP@ZiNh-;@K}ZBK@#PPx(DNC1E|#)bSDz>SM^U+lVr{n`D3TJsHM=L_"
    b"5iKA;(SSiF_&+@PdwOXdUEljW6K)!a18d{~G8fPJEvx4YX+aE^VRTjea*RvE+(~!KDmem^2^siLNJg{akOfdd|0QL$X5;dTURCY("
    b"E+9F2&ytD{r&)HMVLUqo8*LB6EvJJV9|Nntb@hB=nc30o>Y>hR%@(Z>3o(jN_F&=^7sE?Ui<E2CzCLot<C$cs#wZ;_n|RaNqG}eU"
    b"1&#&_?zo4{^Ep>BCG{O%vg~mp6YMK`L{Ciidj)@|aU;DBj$g8F81g4+A9xH=P6G?%^;u4T(`+_jV$j9V%(9^s4-BgEDw4+;+BeKp"
    b"?kpTBqn!3vt?)GDKl#kj#n_d?QDi7uS@Ga5Z7gmSWDbqcI3MOnmFh2{i+TWj`EoWTJ#GY95_Mp8gvF94ri7`xm<jZmi)%zm?0kr2"
    b")U1k(n(=|ywWB%_YGC=|X^4ZI`1};7v1mK!av5`O5W+kk0Mp3I<$5Hu#bPywQ<Z^AhRHBOW-&;-(uSzQX#XxNkhu4fFdQZ}RV2Th"
    b"*jNG-I-d#?MmUF%4CcOj%;PF*)BzyN^VDHRlYz%zg;n~TrC44V6DYw+WYArr4V!9GGY=%paS?@z0$wB69z;oKEx0QG5@?B(z}tiC"
    b"f|j6d2{pFxETFL#63o0Qqdt}$DHmhb>o(o(G0<5yP>!Q<uUU(3(HwyP`ILS~TD3b!E|$$WvdZXUBC8y@PZ(a{N9kg;oS@5_{@T_?"
    b"Ad^-9O$4!<B8dIp-r!%a_w6@{HpNJrBDT?^Bk!n&X5Bt}&cD66YDWehEthlucz@r<Dnk$MVt>X)XU!6PiIyXBH0AJvBs||LBJrj0"
    b"d@~lF&mh`$9dzwsLDE{75K0DIq^9q}1FBdp#tDkyQB78mIS3o+dwcs?dBc8?aC!?H`8dcfH=UMdJ2+U3WIA+lABwz`%yJp@V^ri0"
    b"Sc)6IHd!!0f4uPGT3+=e66pI%U}qBg4Bi&l=|W_CS!-TtmyN3%37=7Cw25#+3&xT>(6GKz*mEMTs9(Xa{NmV*%z@wYEnHlvYmMha"
    b"cGQ`1YMStyQ##QmQIBoud)$33@d+IBv~gCuY4xmn`|7NDE&>0o`%IUT?5>r2D~-u5Ck9x#9wTZ_81OcaI6%)M7gV71{Pw#+A;t*-"
    b"U@j-W>Fd`AzfMcVf>tb+f1MU9m0x87<XuQuqFsc)sr!KJ0*`)zM?aO~{Sy;o77jq@fKP)&prC(VCQ)&@3vZv`t#*BV$p-ANhC>3D"
    b"1d`~nhiqW%ti}oARL7F$<@fQ}a7pmX>90wkEIbtohlN7nWr_U`@}Fsz^0I)(>z;ChbFP>GtteX>F`iwvPa7?(ebxHJWHRjjbX#N;"
    b"T9mghU98w3$c-jAOU<9m9$a>?MHU~2iwAUeZ;wIazW-z4!oh->t+PR4ZUzcrM`U&%Dz-xgI$j<&X4^}E20EZn+4lwmcPii_Ej|tx"
    b"wD`#Y=~GHG0?0|k7C}rMO(Ue$=8!aj5{$A@NU-lP40H?LeFg%BMkYi6Y;s59mqY6$inS<Z58QDm(%)P)FRxpTOT5iH)g{PK_&p8H"
    b"!KdLKoUNAH2$&J6av0h>7U06~NN}2Bt}ghjg($c0-AELO5b>4|9=Wt2vhK&TKJ0hkp&$z`ALKM(@=?143?nlH{b^w@p7GFq#+)|s"
    b"&q-4WQ#G){xxmXK$g9fH;o;*DXJy2hY0MUboL-Yv>1Z2Mv^hy@Q*sdZ6{__OCux7|G9J#tv)q(EW$0s49}2DWnZ!oXfQ1CcrEs_7"
    b"B2TtnJ7F86AHUvD_NE+k!Bq3rYK8X<UJ(7li-NRi(O5@8$*S9bnXLm?r_;vhD^CwG5)6-js(LE;0ss1+qeq+QAQ2DRrSWFC27)fy"
    b"Jz!y-_T?_7kPT)|vao_;67+=EKX4d>WB{+R-IhcJjKD!g@MPQlzT*rAX{`o8R)r@sc_{SR6%>B@wsZ#=p`py;V33Yi_Ekh5(o?6`"
    b"(&$sWxQ#SQVT3JFn9;tui&@GinUS|zEyjQwfr$V!p4yz+bt4US3GgysQEMJ!v}&*>mT49SNTp;Be<}gVDmF?q9OGuLV4o@DmE2+o"
    b"V!RQu!m!+O9vFW7hBj?H#927In7GGgreSz0nJ#^x@#PFXUm1u5FhfWsfanz+3zvy`HWmRbQ_=JBcGPMX%5-c!m69j2ysUDttWZV<"
    b"I^$nPrcNJ+rSw<KI0OQMMmpOF9@b9lpaXgHJ(U@$zlZB#&JUEPn`bjkneP$J_o$Gz9=7`i2Py9>Y`t<4am9MERsOH|8C)ko-kV~9"
    b"#H(8Ut*ml`-cg@n3`(<D*8+?PSb*9z23-ontDk-9D{z~Iz~q)e34-#DEN6_rA4@oB-88kQl7TE7GwhwhU#9U?Fb*oOwC)N1QOG@&"
    b"!o_0l61)q*4zFJW`}te0^!oK-{%?TWLnC)kdHuRrfQKf3s7SSq@2CxQG%MJsSPFduoDFNUIdNICAKVMXh04b~ZO2F4jx_(|ap90y"
    b"S;~h3WVI?w(#iJG7;>hK9<XE4iCuezx*?Y?S@|Mljl2OKKcIA?eF+q2CSKv4iW-9%D5lbyG43cM*%U}F8T4RKc%`*IXiw#IG@A-E"
    b"W5*~GgV!pAi#A0*RGGIe{MX^#$%wuCapFMDh@A^L&dUFWh6-4X)v1Fnf7<BYiqGBU)ue%_^wC$E@%`aqHX$yL)RCkNfp}Tg2EFzk"
    b"{<B@*T6z<2dan?+uNv+1M%(JOd$pEz+U|96(xsy^5pv{Zt9jL+x5a~Ud=#^CSSo9;MTc6WYh83dUDd6NU*IXet;D-jUhY+1M!UQZ"
    b"yP)Hnyk&$QkM417EjY<1n2NSfjSJevH{D1sIk8vpq6wHM)!&S0ufRO3${cR80=p@ZCRJS=KWqRB6Nr{>HBe}e3ds|NH%cQrBY3aW"
    b"WMzVsZsHlgGLI`T8ox8kYA!Nt02vR5T+kT~(|W8?B$D$uD8n>JJ9?wocZudN4@7fqO>^{U1W`0$l1n-zyeZ3a7SsIu-W0V+<i;of"
    b"FYK>Ayq^-E#@q#B|H;IprZg^wsm+`}L{Mw;4XP<i9dt|qJ4$%s2o)G$W7d~};dLmBVK{{#Xib~U=r39iWJu(g80a#ZjR#m(nnXsB"
    b"n=zX*2v{?wXfqLuYtN;Gn7QdR6+(ZCbEXX2HOPsmAj*DQ?5>zHaWmHt_q;Zf&x0h8$}yS_$T33b30hW@JgRX#;miMjq|O7&wgPCV"
    b"Pn$(jsE_a`9AbEHEEnGWy}L*W6#4CUBN5`jzri~)xp8<8R6Qm+9?7~Gc?#kUK0NxNO_8L~A1BaOwCcn6K=fY^OPR-?6P2@=Y#*Zv"
    b"1jTAXm7*bFm5-kLHL?W)+LlP4Ua)I~z|i$yOZsqLRa1>#_ydwdRb`Zej;YW^(;M{TMmT86uC?INpR4d!yg5o1R{f&Zu{!O`TVW*q"
    b">F7B8b?4~r&sBDNb0o8;ny4trf_smij?f?%S`i1xsXON<UENT@UN*~*fy^<}rG?tn*q&ns0BgRCyMFvdYXj|g=&6O}2k|z|_NKlj"
    b"_0l@bGPwIuyY5-7cI{LXWep8!oUbF#8IkpZl3XuXhJlGa$4v)I$Cxj)m{Sw?$#qssG=Yh+$d5iefBIGO2*PY+6WVk+?loZh?m>C4"
    b"e^3^Q%G|5Pa?&!N3x(Rdr+vq1ersNiZr<8gr*->X@ABzn(E8<QKIlGlCigcFS3jS9?0&eY`41lsE)Uz~^Yi9x=iSfc+VoTNQ@uMr"
    b"I6o<#G*3&9-FkQ0IPHBbJ(Px}!^cmLJHuaY?7`7~y;API`%<6OzU_=AqsFJ%XmD6-`JYC``bn)<aL!AklSyaw;rzZebn4H`F9%PR"
    b"b8ot=KNjCV&(7yZ6T7#3dDdFJ{P?zb@TqV!`Z9CB7T*u|&jy`V?d;vr&EWp(YjLvw!Sz?m!$R@Ca6U87XD`oYS0`VtDvvKmN3)CC"
    b"wRd*i`n(!`y4bn+x^i0PVscczJ{@1o&Mz*?kL~*Bj~AmI@9pUFsQ9jZ*gD+rc;&Ap@7+!1`f@dOe;GU+9J<cU{iIj<**j=2>L+FU"
    b"@n(8D{V+4%`^|^p<!AGodG&POx|&`+d~x>2zg&(6^VR8-StxaT*Umx9beH9yM^85&E=pf^zLoo(m+$)DChf=Tig{T0aDOx@AzhBj"
    b"S0|IpVSUHBeE2jh+1}~0^?dp9Q*Hn8-SsbKfAq39EPXaB#SbOFTQ*<5?SH8aE}q&>{o?XdrG5T!+4Dw?hko7kE*fVCN1wf)-F~H5"
    b"cy64w+jZ}tX}|AW_|9SN^G@$^)bzeK&Q8yU^PQiErF*mU%kteff9Ffjyy(0iw>~c4PYc&(?`rN$N`sGsoBo%9J6=qOpHFKI_si+o"
    b"`=hTX=D{z&yuA43)3mr>dq1%EZ-%S6`*8m4bag&|ym~h%7cU3>{pE1KyYF-d?*{!r>*%D^dq3`fh0{l7QX8^A^!KVda(3F}eE{<b"
    b"TRfJEF74~#*uLj3W9*gP_vj%z1L3R=4?lMCS7qvaQE@!QFA-z<R_4W_e9F-o$E|^;Stypt`WewP>d2XRaSL8gRInA!bZAYNH?93{"
    b"uia_rMiwv22ON*3P{yOxqMLeDgI(a!+u3ysg#y}159xa8y3uL2Pg^PN$X+V7yGUt=*HvX|*X`9hJp*{SyX%i;%Q*BxJ8D5(Dix(M"
    b"9Rxl*vT}zRM%cBTvn<v@XES9rvCG=@0c4!l#voeQ;sS)yTJzkQ`x-|R{AN4o3psWN_pWZFp;NA9Kuz$-@}{fV3K~xBIRZ8v<*yXD"
    b"E+w8i(KRN~c|ho_x37BI4#R2+s1Fp7qG{t!oKjLAx=m!y1SsTZJi;N0O=&*ndW4v9a!|D?ry-4DD}=H}Gh(p=9Nq$33RK8$b43R<"
    b"C;$y~Wf$;UU%3QV7zlp6Iv@c^tM@wmLT!-JF}T}cw-O*)z|xlP_*tu+bQ^$1doVyLLn}NT^wnd8_aA&K?|kS4Eg9deCT>FFAZP8^"
    b"{YaSYjy){qjaU)508i?B9`s+RR&zRDkXScY#IRe9Q>)vmy$805OGzQ)U^QhkPm5_^?=-~~jgmsd&5jwRk?2JZt4tKY66a-TQ*;*7"
    b"hUl0<7dc5XkZ9!d(!RG=xZRnFYFp-A#AT73eUajGAh+@K<b6ng&tFX@_To7QI%PPW<r5u>7hb~fBkv+Q@3c2>H1mLNMH1%XNMi+`"
    b"WDN4>UhQ1F0j{F;J`$O@SpP-qeAJCNfF#(V>36uGauJdq#Zwt>e`Q<@7&+2A!y+_VO;Esh9#9kEu{IKz*Oc|(AIT-Y0z2YxI7B9u"
    b"1+%cRsl36K+Lc*53LQXHP*vSr5&h2KXJ27^k2_seBb4BK_n;$D7X75y6G%_Nva#xp<j*e}4CnW@wOEcV=h+#%mhCtzWJBpA+5-UL"
    b"6y0ap9VZdtRl8@UI4Q}u1;K2zvxWuys&~_67i{wd$Wc>_Wz&reqLD~zHN|L5Dpds1-+Vl_hPDT*7~>`U2E@hOzQRp-#N-IGC|$fI"
    b"+`h;GK6HPlxQK8Tp%?sSKJYhF_i0XExr`TGw_3!H62!@F)+N+`!E!@GFBX77?qE2`!kv)Dj1bvn5MftH?Vk4Trq*hnH33IPCJ5!!"
    b"0LUMGce$Ed{Z$74dzE%HN@UF9WMX4;?wsoz{5J!)4Ue8ZR<TTee&%@l*RRd|-!R)AFK!4zxSG`}eFns=5+`MJmTZu|fi5_3EY9W|"
    b"OfXv3OEr;-NLVmuagNAHww@Zj?XyXdaVcd^{F?_y@oyHhzlm#+rQDH!SgMplXNM6`mp=j;juJ<la8z`ii%|f4&tcvgVe<(1&HSs#"
    b"-vF>9L+Ky=eZy}z7Hb_FkoS>LL;f~q!dwiJ`N*65w|eiQixAcC_JrS7;<8NT(o!zqS;(X%4cNE6@U@eh?k9;U@R3OvBH@Q}U$~2X"
    b"`p`a(X;6QVm{ZXzi_FV|1G8iSw;s$ER^Og7<y+~rnTmg^l;GYQjQ>#@wH$iTId<O26%nPSc<Rsu?8{D!5OBaK?o#?GS}8HcX7{Jf"
    b"XHa-53}cVt<h02k2T2ky7S&`K5Kyy+XaV{`jL6jUU9&E1_qD>7%UchVSPMF=W#p_mqU9L1PNUoCX*XAIui783whvTmP9N!f)YzIa"
    b"S@6Ry`dtc9Gjf^78x3a8YQnpnYWvhl^ZXfe;fDvSDaBZdF?=aLCwqfQJ8|wz%%g*%<qb%08Thozo;TcrNub+Fx~Qzhl&z+eIO{t)"
    b"*yh7q@1ghz@eTAHBYf}5bMn&3SEEpgxMIim(slh3(HPshjGXv8ZLsiA*CAS(Q_c#Ju^t|rcCR&mHe8awf55VJBZWTXbNq1*+D9>D"
    b"_|S7O`<gCEf8T*#$v$xlPo+VU^bXe{ppxV)rNR16o6zgwHecQPlmCUxtoQyJ5svlJJd6rQit;#vi|{egkZb=aJcROswnGlUyTK?d"
    b"KAaC@Y(P~K4Pw0jf9_d4hp>ebvjyObI)r7A9u9){mO0Ak8qZRjkjPo9^hR7nHXX95edv(MNb6oVv8oVdiJT3Gp5xhLe8|ZlMZ|ZR"
    b"ArzfH>!((|Yh7vM*;hmBbn)M?&ogx>kl~A@xUAt&R!4vBt~T=SM+Oe9iS)S9Ap@h+tME@R#Rer$7KY~7h)>a>_ot^=jnl`Xn;7IX"
    b"RR+b#(^X8X9i7%&rP)iWR&-mqlcOEc>b0hW8ST(k=+&%)pgb}n3rCNByvkCwTFzW%S>PE<1*fCq&#4Ple2d3Z^$rWA;_ldcpd>})"
    b"MOE+a1D1A(E}5SYL(1~&jQhl;?<;BZv8y{d;gdy2jm1@g=(T)JyLYE6bj@Ind9yhMK0s&Jo(S*h<!CWm-H!z4*nOh~23ct+x}ezq"
    b"(Ag)=1sVx8C2;y+Ohd~}XWI4iax|On`rZJuee-De{9c3u0LS%mi-EE54R110mmSFE;1#pL<+;Q3!sp)5i$UNr9U0gEn)4Tqfp`1{"
    b"Y<yrqX=CTu>o;#I%yfvKz>%Rl{}>JubH3)C{#r8g{QJf5`!Zgtw-}6B0D9{m8njrGVvd09?hv3)rdCBZUC?-pM?}|JJ}nGq!SpOV"
    b"iH)N?`i)nP444J}_Of7@2kCkD@MEl@$r|QJ>*miY^ekQjK$<+}3Am+6gKlTQWby_Awg@Y57J13-{70N~ti@y0>HNi@slPz?7<npr"
    b"<EO}<ve^T(l?6_~iH?d3>S(sS#07Pv$~>N!RpD|K*ZSi_Q+!Pz^WWwG!1+67LNKE5ls!{z2tldq%*&fj<J|htY4+&Crs$A`CE^z^"
    b"?S3COFW>8A$%Q{rS_ro^Kw=G-iCA@6?ipMLPa9@|bYTSs&kZcQzHBB}NvM9rfEwm@zST#AiD$VJ47HBG@}~3E(n8~R_&z>3HY+;%"
    b"-K|dZkH!M|_*^K?a*S^nJWpoy+EuO9KDXK(>-yqT^2~y70BdL8uor+i7@y%=zf-CiA+84?uQ{%Ni!$lm9wuV|lI4<~;tomGu_$%q"
    b"=#>bg4y$GXQ@&;|+&DA$4YEL+g~E&700BX$GTNipAU~S)4R3Wwd(I7c9^H*Iait2{Dx(mNEKAx(ip(877L@XLL)iPtYX$Gxhb)?$"
    b"WfPVYkigMRVI+f@%b>vI1Hk=;a`9SOEFl_`fbuaSAi8jRxYb-lvN96#ih+gHa%p$Mk-TOS*2eavKd_Hg(svP{tfOqRa2*#@0OBU("
    b"k$A~1@uSnLR@pjbnG3$%`Irc+2cjIiTJK|rN!=)rxWgeVNjEYO7DKBK`Z(Q6Tb^$TLfF>tpqRW|Sqt1!pxQ9tvWUh^(1tOc{$LL$"
    b"PadKHUkqL)Vm%ocZ>A!Yw0lajD$Rz0)rUO-M>hy3BYR5zq+=JoiWw-CK#F;847>%e=m>4xDWK5V*kGZ$7WnS_hHVB@?5)Hd05{Pa"
    b"idPhfmW^}Sv|#7~kb<;R$_=#r93s0W1qv}Z@g)yDXQ}$6WaM1Cz7QKA%x|{JtS=@OlYNE5jlIP>1qQOK6fK+sPZ7n}D<X$OZs9YR"
    b"6D9q|Xnf($T@*IB$JyMOFxhGG17=<|X|j|Tpl+c`b{twcgc%W63h)BG|I5mqItfsz@2CDy({Y3;WqwT|#IXDwG;$>EQ`FKLEc>E{"
    b"_vj4xOkLIXwIO+>Gm8)^t^yVepQ*Tt;Z$UC<EpuDQ9?!KL6CmBv#peUvTc3tmI|<!d=CWNr9E}gvkqyza|)WezWr!6jwU>>762*_"
    b"y|S2_nj$q-=28@A^v%>?%_&LmfTqd8iT`5AAk#bvtPDMwV3$KkJfHmb2=>#Ng&Wsm8+U8(K<4DvKiVF6FA;cQCNU&gF)<ZuOVBx!"
    b"*%JxQHqF(*Kzz!-$l)7I#<8b30`7y^f?FRon=v}w$N->hdm?`#4A{h+bw1rukPlKcRPB2s(G%u?CTg?H*D9LNiu<4|(pcT<6qzUH"
    b"hziz8yVg0it~>3sW~;%noJ(0zrG{r8L@ULx7$gorBAWqoJFn|vFc&cbJjJ5Yoa<sdp#zCnloXp(KvN7P6e|u@P-ioUVG&8wZpPBI"
    b"ixyOCb?z?UkY!0_Wvc+o3x<<lqP7Nm4}rHIWEEzqy|LOW*$HvJERa4(R>dc3q?3k3KO^_a8hTGyu{Dyd(4EW{&peWe1mvAHq!4r^"
    b"1)_Qzs`XS!024%pL3#xP4MXfBc{p~WS|27hs8Wyp{b;>2IO*{nn^vxDV9Pgej_BXN7AqB_kk9Y1VQ*=GWBUJ2`R?}kI9{%UCMps?"
    b">&N;I8+{KzlFRSp^cRKVll~&N>#rs`_9~CxkbR=4bW=|Mb;|QKusFIMcyL_ckU2ZUY=C=|#oNv4RM9|UJ-|b~Ar>biaZVI~qDZq3"
    b"ZP+8ti^j)NQ8zfPhlEZ~?7mmkz45$MbW;<d(~jonN44|b>eMc+lUlc7P>x3H5%|e$K`-!D%zEFb_u8Gb!4~$!!dmfSpl<V*h7r0Q"
    b"vfWnIyPvLl7mZ#sJ<of8<&D`P;w^EoZu_QFZ&>yA<z=&HEN8Q^GqSyD^*5bUCm=}V6xV-G8<o|y@~IAKHE6G0fskQK>D*ZP<+MQ<"
    b"{a7rEa}~&b1p5_Z*4Pt4wn!%f@1Am;C)~csyG`KMU_GQ5K0qCAJca?>mmvt{U8owR8riXul^yA8U{Ju3NXLuc!L5NG%S8rDaB1GZ"
    b"T4i5}C9JkZ_@cLb28vn8UX%E<<@vJ3yqvwcLn=d|a3m*UV^-$W%!$mV%z_c|2$ig+A$OO@PB<qs@7_e|4JA((&9WFf#eL$UHQ3P_"
    b"upG~x?hCPwpf7?(qGYPE4a)X=8qsiuj-2+veP*|_$Zc<P!69i7=V$`w$Q$e_Fb{Z2+(S>jw8-f)|G+}P&|BslcnF}=b|GU3!8L-m"
    b"G>XguU?SXZnKhL-qk&$HkG)Q<j?U6JWMu2Y+k*bnK{+p#siA9bSdXALEYVvHKvq><en&T<m9qcvM>M*H0q@vYk@uVK68xC~Xh2t~"
    b"Qs7<WjY{-gzpo5TTNkSxA;<QiRKve1?G5R;;7_T#jcg$gbK)Ugi|=tyEML=i5V|tR^GQA!CM!?perbS5n(y0G<As(C8tr_HAxM4w"
    b"xKP#&{HLNDW}du=F%x<DPEBF>eg~V&C%2It6W_6M@z*kr9U~b9ig1oq`0rTBo8d(aRS3<9FNuJ#04%Fpv6^6k3E(!sI~wgX19Me-"
    b"WBiL!9MT;;W+mkNmkfhRsK-lNeD)lbP{@QJ%%Nq%@_Sfx5QOt{ppeT(=huQxUZ;J%ab2!A%nEx@f(LvkdXR)XUV`?iTfJ)@WHfRN"
    b"lKb{h+C`x0h2)QknRfL&pz+tI;ZXmH$1N(E6OQQ`B3Pf@#@hVv5<IwzP-3;O|J<y@^mbT_vRWcOic;p%zBfdX0?N}%5IiPQt0wwi"
    b"zyR1oF2<4H5hXApbgJ%rWE7R6NOGzdx`9}B7LIv9`zHVIET~3~+44}`=Y=uo#Gw-|zDKJ`nh9Zm9il=BMf*eRT-2+dGb8GNX`G_?"
    b"i#KCp3DeF=x#L79*X&@&aik4WSVH+Dz94r&b;)8b1^V4_>YE+;4IOWH@D=(~Jzc5D2+SrdF%rsIbXb!NOF4cW<^AYdu`FI~Bugv-"
    b"n$~))_gF&0&^QqH8K5+-IkG^tCzuVxj^>XMqDBgN#0Ur|j8{To@`55^TS$m~-7J>Mm4m~hm%1QGl+a!l4&2zJVZyuS!G81Pa<_Zh"
    b"s%!IAf9&~~T9Y_qAU3Jy5St<^gyAypo&<Hr3W7xFJpYP_2W6VOf0rBuRA+R8{uv*kU4TX^&d=kf_i)96kA!?XxLNBzQ^^8WC?>I_"
    b"*mC<AF~`gSLlk8fTW#praZ9B=41RP1cjTw6S-ey59N<u<Ayxj_VbD7|zWa^?G=w9TEJ6q+AO>HbIyS4CfS1)EX@@s&GpgzH4WNhg"
    b"A9{`}K@<bw*Trml&u-Z9Qq$rl(S@@CC?#PcJSoMoSuElK7#)IxSqafN7pHb1E8mJ9iBt?-?D|z`7)}7zo8nC)Ko;}7P{5pkpN6$j"
    b"SvnX3N=TBaFpI%<u$lvZ!NPgV@#9vc=`AqhGFm5qEs>aDg?sGQEFYUkcZNRpmdmj#0eL?2tLD*8*j)vFXmm$XMZrWFfF8oLo#OG`"
    b"cR@K=C5i|M_=ayM?$YMjs$~L=04Z`aPSswRHZOP{Dk6T=2@z8u`dUHDp{patVfcANGxq^D?!q2x6%dXJg$g`73ZB_o&PGW}_863G"
    b"4*ZjR0#mOKq+vO*gFGw(l#7XOX5pwZv_aHM#(M>p2$i%~!T;GPBl2d<TBkm5eP=djC;!E#>vr#=(QS4ubPlSwG03*pusSDavgb{g"
    b"Ca<x{^ND~)O)(|`7=U$9;EH4WXk|@@cq&@P9%#HWK2(IW2|Ou5no$7N;mMk<mh;uJif)BE`(2~&M3o59KUf^UFhw&nusoNNUqRpa"
    b"x@f3KaR{vDLI>;pY{o((CaYy49pqoMGw;d86yHNQjzDqe=Q1l9gqBy3U&hbq5=(g-;3)H!yZz@~_$MSZO8mvGzRZAJtdu}9juTa>"
    b"V(PN|dyi!zsq;_8gb0aq7gdP(a#)WX`v>5P7Ug0gU#+qy;q8<?ki-J^GXDym-a?NZa|2-@{o`zvbfyIpFsLq?QZT6Vy67w<iq=Zy"
    b"!04I))V;Bbpwt9zK>N$UoEpJ+TZMUfd|0m&k^a9AFJZyNIgo|-^k;oX;0QSE67*L+hC{S4&xX~ZHw~ag6I%sp5<$vLCS{?Hs3;J#"
    b"2t@a4^^oVoqt`649C<lWlEMV7a8gRrk_xw~X$IRBH!Pp4p<m53e??d2Y!{5-gp8J>VxZ^P5Lib1GGu5(5U$U?CN!=CEFx%*;!pPe"
    b"n>$}vre$CX(OuiYq}|Lzl{v;o%Ne6`VQZtAzuX1(aZejuq#5)vqXLHQh5Pr9^+*nC4Hb%o!_uKa!QMxQ#lxdyft|n+Ila<Qs*$)T"
    b")fzG@%yBr8^Eo@eRx(dS=G~tJ@74#NEjw_fc*LS;prX~^6}8T3^Het?_>1EepIKvj%6v7xCr?Ph#4JjA^}1ut%uSlTWX&?$*hW#^"
    b"M#|fO>qFOFk@q2{<G)kr_=(&PVvPCd*#|*t%*TjdZg962Z#o4U4`Ck~))2ye;Mpif<M+4AXH3`VO*pEeD2XFXlD7kIy^TDzQ6)qB"
    b"9_eHZiUouHTju{d>|c{VH=PaiEgZ6n|2yUg!ry@&3|;N(sCLQVs68t1^kJg+N(z=s?;R%hAzH-S2OUSGDlQxM79UUTzK%%5bY+@A"
    b"Vh93|>)lRhhyB>RHi$rYERQ|@im8|}a8F}_dz>EB7?0Bhiu>deyJ5bcb!w9EjHveaaQr=5TtN5fmO0T+#l-OTfYNwmbc)x!P3@B;"
    b"8ssg)Xpq|aCBAjiT4z&;=$lF*+~y)leNh<k_skL$tr0sz_gpoqRFk6SshDAM1piu=*(gTV(x?O1cNSjXMFLk5Hq-C9S#MW3VFFQW"
    b"0btm{7@DD^;;KoK<@C(0(QLlFSUBd_5fsgehiX;LUfk2~d$q+qh5ui(daP{T^ucQF`r3Nm=yaRytGv{E4_K6C^KLnPcNaYXcFASH"
    b";MFm!I@VPOwRy3^x_~2hJg@2?Ado}Cau+k&vI^#Wrh4Z1WXgHooxFU={s7_d8FR%r4;r20#j^I+JHc_6c(}7epFT-0!@-Gie$&jJ"
    b"!esI2mWsR10xb;KKYJ$Bj$xHg=kn#-*fdte#%2U+c*wq>bujC%JG}?kWY36Fzj2tL`Qp)DRCRRW3MRqo(+h8PR{(>3oylWJRy2_I"
    b"bGLn^<(!2}4o_3}E15d;*>j+}kGuCPFB=;E2<P$fao9&d(*{_B@YQq|0c{qGFv#+G?pCku<w#oSN%IP$j(*PYebE9ikmN~uljlst"
    b"2&6r8uSgYeIZ&9gf`nmnS(48au!I#E`E;4i4igq!#v4)#6oD;1?~LdkR_>DIZ{8Ti%UpZ}gD2>uVolYv57-XCXHh~)t6Q(N8qtep"
    b"<{%*#yR?8$;(v)?qFlR6Q9eer%C8|s8ReB>Mg$$^W`Xl*bUN+Mu}*g1*kmZCsQV1s%B1n+EoIe!4f5HaP4@<?$sDv=nmMypOqW$y"
    b"x(kOkkP-QD@zhn4(h(n<(o!khNQxP5B=KClEW1=Oics1c7HqP3u~NbwJhvXrmlogGIi%5?#jdX`v_Si_@gv%zp#f@Y?4PI_#uM<%"
    b"IKt3d;*C{}aX#^(tv|pmRE#2qt1-&o{S_KPkhXL2hPQgi8ZCCr-C?bEJ|ETV#0bnQEO0}h0mxe#7@+kYfYoVSw`!j(s<7J4r|*)#"
    b"XpJXl3{3J74hdpQ$2^N7UMa9B1{;_tJQ#TP{S>rh&)JI%LH2R1(VUAS)6n!Mq}eHR2de6;<#6{%CyIx4948n`K&m;mOaq&(A=ktp"
    b"(1lAv`mc&|+k8i6?K<?qX;_Vq*X>S^Z#_-dc7hPUZFe9a5HZ6BZJZu!FZ@?1MPQke>WjfEEspc*3t!h>Xt~(>;t)oPBQF*slYZ9j"
    b">a5PnEz8bPD?F()I5Br{v!?EhZVp6WymbL-e%tLPm}{Ni+ISc<%Nc8TIh&tQRKN|>W(<MxOh$XzdEbB;p*j71t<^lOA&zuoQ<Rt1"
    b"Gu?oQe}LusWY`Pv!?<ngu^e>cWJa!nFDplzb(%XoKRf!NlwTek=t?pOIj8Jd!w<+GWUFh>uZ;n>Ax)!zZK2o{UkeH)T#~kgA8yQM"
    b"ff3LKB~EskZw&QQ5gWB(h3^xbqT6Vlp(~Qb{3&2!_IR9ox-~-|3;fuV^ocxMO4#+R)@<qPAhYSP976USOVFPHD<9o7W6~H&rxr-3"
    b"QO87joQs)exDp4$?Xe&eGB4v~qC4y_Fkz7vb~VR4o&}2w2)v+qxJe&RC!thwtD=xhUd4u_8F5XB3Q%hxC6D3!WI+beLk*`Ggeg?D"
    b"-*mcQ2MOj_$B*d0r?$2pU`^0P?|V}{(TY{IvF5X{=&F$RI;?0DZxaHLyk04=hlH-g6ack2KynI!JQOLhkQ_a;Vw^nK+Ja^AFPAIp"
    b"KfJD%mlzXGHyCMPVX7$=NU?y}-UOr>*|$3A&8W-5MvA@`D^txPq7?7#A%4?5EEx1BX!Xm*>{&8e1Z}Vh5n%Ks8V$y?**uqE1*n5`"
    b"FWYY$j2FZ`;r^r;;ZJ{pJ!x6USuBgn#9J1=wk(}(LuR7*)BgofO9KQH000080000X068$~2>As70Q3+503HAU0Cr()X=Gt^X>V>X"
    b"b}=$CFJo_WX>DI&b}=q$b8l|#SKDqQMG$@8uNe7x*XsL)2P9YoNWd;45)wjaRDDZEj6G&%oM?f4<p=l*zJovEOE?`Twv!l=m3RON"
    b"%N}{UPghq}SDmW<=~>e(N;j^qXv~ZEn#Jq0vzN`wo~Egb4POfJg0^Y#yu!AdX&y7JDl9w33iCSUY`j(^T`^h&77}w9;W|^`jL~l8"
    b"IuFA%#dbq;yl4YW*IOm6G!^Y5<1(t0ZR8?mo?I@HWXdKGC&%SZ#$_J6p5|e!OZAdTu^YdjF;(T;IIK1_cGIv1;wMaDa++!0PIbj5"
    b"uT!@^zg~k0*s%jHUJcFW;ti~&zPUD@FI_|Nhix}?b2qFTx+H8I`n<r>x7T}4-D(S6y5p@j7ch(M-!an1gx7CxUNP{&*S!7elMl}t"
    b"VdRSq2A&`0xLz9j{ii=R+Ap>L^vA``)OWX-Mci!L_$Kzb+9TQSv!A^hyE#wo6looYHJml)>M3FOh`w9rHf&4DW4l9Ro?FGF7JJaV"
    b"N>h6^jCgK<>uFt&%8J8A^&Co<Q=7Z<iy2<;hY?3QR%!FN&3j<#&byiVcJ5Zy@dwA$Z7w(MMcttrQoE^3jnrBzFP=XDZTl(jFv`@A"
    b"Sh9Pd%R7>|vDO*oopTRy2Vt5yrKFeUfw=0Zo%v;?RkdFjbzc+!^}qocR_(>KlgaML8n*LhJKwWYa_6C*If*-HCnQtes#Ee#SSzg6"
    b"{DjCm26NA)v)r3gLLb_!#R-8a-%-+7W0iu{H^8_1!=Hxj7<0SokeJg232kbwvFu0|mW(d~KTaW7iottdFy?eHJSUe#Hpym9jC)O4"
    b"Ybls9Du%F6m_@mQE_04E0`YPl5NFr=$U`9GkP^)l`|t1i-!gf~iS>ZktT9@{KK4Vr59am&o=1vD)*OX%PUm@A#_6&esid%lq<6uq"
    b"s7>*3xu)QpEFR_t@Fd7hc$JN^io7kE`$$|SGEOIU%nFxX%0mkV>WB5M{Gg;u#(G9Vh?u;IHd^IM7Q~sd#3CncgbzwVQ(Ih8F_q+G"
    b"EK)~Di+iCwW-vlt!?YR%x4SS4{^mFrjzz{oH!aB*s~s;{nPNHq2rq;x(iR+BNWK`ZiYZJf6YuO&y?c6_EEUf>RHdV0S*PR_++bV^"
    b"kV<5e4VIIYIx`)0gja>qG0Q?A3+HZW^6j&u_}g(Ye<~NN6I^WN|6Kgv=3?$NzE2@!YYp`K3*-^o32%fHPa<Tbyt||4X+j3AaVbu2"
    b"eTtCX<AiLC_TuS;4CawZx)3A<ozRFu@f3WL86`?OjWpMsWON=>=%XNSltW_5P@E)@A0=e<PZKhe=3NOnpzcwL%v)xZ;9!|h&^{7U"
    b"mb?@m4-*R+o~(%66>i8CZGy)lh357#Le83j9x3rm(U@$5Kq5yFFjyX4G5%{Cm31!HYGx=WUP=)tfmX&C)4z(4lMzvRbl#Z+_lcV*"
    b"4J(C$=iq7<nFLiE2R}sx{T(-4NUmgXS~5ibX+mBPFQzx^_%ueo9XL|BK3=_U&c1o|ayRhLFf!MF&&cc%E`Ayl7ea!*YtW*w`w&G!"
    b"e+1G|EQl0vF>*ReX|-WOCxP&(wUb+uFe6YqtO%%&Oy%%c&?;`3B_c*R$rODKCMH5Qq*O>)^k}N4xse84Sz#fE7>WppI1mgjeNPKo"
    b"PiSbEHKY<+6clXfq`*&x5Mn~)khJ6zW#`FyWm1xYhk&kyG@3>J#GplkSXl&}RE$_9Bgw3IDxmD(3Zv*PD9ylgi6gq1!M?>4Wo5HM"
    b"$8j%c_xHTMy98zC_4aVhLts>js~5}b5V;ND-Nm_FEw3-l&Cj??e$*h=>fQSH-|&v`KCtDz?&Bf)i@NC^{&hXTrdv0|W?nYU`zIFs"
    b"@yo9V{26lX23tR;@UK5R(gut>oHsQ?o6o=e_yqc^JfnWR(+0>eQ2Fn_?R<NasEaG=`*z9zrd{D*q6P|eQ`v4W*44p#3}0%gym!jz"
    b"zd~K-<dNvzRZKDzL#d4O=&V3erk?Awx6l3rP)h>@6aWAK2mo|?c3tj%4mGO}0018^0012T004Alb98erZ*y~FF)}hQW?^%5Uvp)1"
    b"b7^mGE^v9h8f$OcM)JFU#g>Q5k&dEBvh%1B73V5)?5kZ1mYep@5f&7=lG*SDJ}l|d{P&xgU6RX(k_HD<NMvyzGqdxaSsI3M8D=7}"
    b"oy>a_>}Ii;vbC24TRRbK>tzqjX6rnJ*(kJq7DTS_S+r)^gJ7{py!Zk3`su(hj9$+R;wZ_OlkH=X_SQ)h$h}eIr%X-yNzNVHc@V|w"
    b"-_t0RYXck570aAJ4#qI(d#hr64v)poBoE`gT$Oo&D3$<OYwkoj9;?q%Ux>ITSNU*69*8h6mR`ZYGzzl>2$V}w$4)XHcu5KFV!?mC"
    b"e0z7%XO}<!Yc{>Ry!n~mzWcGy=9j<CuK0Y>>rJn2ra$qE|F8)gzv9E;5dZhi=L;BkIqXg6zwpJ?<#Yy*BbfMU_HTZ1bM=;=-=1C1"
    b"Xi;x|J9~dQ`?Ww-JYLK$-(B3{ij!fVot(Vx^?Ls-S!f3KF7^H^CL^ooighVCPGT~x(;kD*N`%e>fI!xnoUc7!aBd9}kw*TbFs(rh"
    b"Tf!{8A1~Q+W{|X=ha!s7)ZvMjI**({4C4LPAc%>`@+6e}AHX+9A(?5Gn6%KcfJ&stOL^)Axo@NP@PaxMS1Z~Ad*eAkTa)s8<NVjr"
    b"c+3}<*ZlhI-R0C+(t6TJ+&_q75t>G_GAw4N<$eiOqp_HP<Jzw2!yZCuS!^<q*nw8Zx6_oJtEJb#S}#<f@EDwXp_g%ProvzMOOSnb"
    b")Mrkda}VH%$<I+JtO`GAQyzLw1XL(h`en+`Zl@Rg_Hr?O-^a&`o135b^ycl1p044CoID=W!2I^+j-Op!RS&b@X4C5Fc6Rm_o*eu?"
    b"OOhz*L_d&1bfPfLG*So=fOyB}(_Xm|&p41~-WE%J6&hW_!D4&?Ypacg@ZSA$$?q<&XSaMYJ-eDI5#q;NSBwKKVaU6Rb@-{K>yZ7("
    b"b~$P$B7jB4(yZj65j1I1*sp>AmXGcG(Uv=TnneN6W7p2a<SxlYgBz<n1zJnG@wvVr25S-<SkvTvZ505(C63uv7F|6W$a9Aals|2)"
    b"YXZ%$?cC2`5*b~e@jxk(ocue|KdjFtB8W1<Q#*)#;llhmID65#CK0}{Q(A=FX(&|SMI0>F^}<aFrBYU~zX!g8-JN=Les#9E;6I)%"
    b"bQMbMplio1aP{oEYcV>?PVl&Xarqy8y*!s4z<N_gvw_3&)jkvKs03yW(8%~IU#~@C7CM02td>Xzfe3hD$2<lnS&-f@K{bqBp|o8W"
    b"oOBwk&4M25Fl4i0VxOU(D+!{BLp!&Lmx<cm#=h=taRMTDvacbndn)!v&5d<|Mm53140mG)p%C(hyYJ~QE#c_I`=rFh2+=QxtV*H&"
    b"#ui!Rd}L0N4Veh-l`m3CSuR&%$265^6i3;kXG5Oz2>J;oG+o>dG)Q+apCxvfLKp+>28Sxx1B9F~lGzZ95mX5&ixj>JM4CZL(W!Z7"
    b"^EtmcKVQu5G~ELta4~IqT1mr>V-6hNK>Aaf4G<fx*Qo%n4$;^SH^QWSeFV~HW2^2{!RyxLb1!$FDj-kU$r8ij%J{H*b^KxH4nORM"
    b"@c)%#oVL8DQcesKmGwSV^t4u&5`KuHj~w=z_24Ik=@Ae6kg;sMaH25KVTy+iodKV!v{>`9{VqG70i*eQNa1d7jiuFVxo_}=zk^cq"
    b"bRUAQWS+xqkv4-Ku7iLQa^Q59r}v{J`(wfqNH<-xNEN|J6v-j{EVIMsko_GUjm8#x^M;KpPn$i)g?b=#$Ufrq-ne@|e>EJAjU}GY"
    b"OCgy}^&R(Q93zw%{2h)_Rp(KfJv)0lWs944V<rhCEkV^kdp~03$ygfYiK8iL3GsMM5PMbjBc-B}AJ9M#t*;c0bYEOkHM!)FTnfE;"
    b"N;@qL4`pa|EK-}uwSeN+(R9U?THwi&eM|p=V?%ey-b@O^c_W8T+6t~)iwbcLs1vinKEo*MijQp|C84cAS|jz)axJFT18-}CMkR>%"
    b"Bid!7%xLWuJ{++;N#mGbKgywaj~|tMYk)zt%BPo3q7Z9kU}EQpIIG8VOkK}0doh-n=);maX|?nQW^0p56-AJPxkj;O%Nmusu2%|s"
    b"SP36(KNtV6E|#p37!UDAVf#y2RC2?1AMMZ)d<~gL!4&$foqUzM8-Z|XqUP<MGxMArU^5l3PP2W0VzeU<eWTzuY67h30af6IW?57B"
    b"3lg5S;nc<5l0nHE3?q^O5IoIVWGS7Ja$u0sfSV*rCiGp$p^K-?$-88NpV%qf{y}W5J&En5;-L7=wE>I)m-Z=kPKU2|pV=w<1h_v#"
    b"l}r_3Q~HIIliJ~><PX}_*k4F(MNUa{HPlw?n%X>_NXc|tn&U%C$Tzu2GgFDKDE;4iu88J|c=W{fVBH_czCg?D<uK}{{MATNqHyhP"
    b"_(!oX*cYX)dTdu?iH(82SXmUnw5}v80T-hR4h+AW(DuP)`%%(okd`|TT!kwO)QVE#KAK8eCZdwqftsm}>7{D`0>dsED!rcvA%=Ya"
    b"7@(Ai5J(=<pwa2*#S-<YqyYj92;Ur%#o)h6KLR`b$hV%GVPDEL5eNI>2R3?Xu_tWw!U8`yLRd8M1T^F|I!A&xtOI!v-sT~zK^YI5"
    b"P%3O4AYgBnLr^y5Hy!K2cA?~_ec;ya_u#}vFHhwkfLZ}uT9jYys{~x5N~^h~yv@3_x>?&N@YPn;nUxHO!b55>2QAXVS*25S0DP2+"
    b"M>3~pAHi0SN&S&XN;{h*SoWqB*atgFEerXoD3fBYXn`3d<-1AK0O~#^*{n*|*E*~BI+w^p)t)OKrKGtWWD%D{0`rWOw=pcM?E*^E"
    b"0>n_ilC7KYTk^XthYk=mTZZorccfda#t>~%wYwM=Z%S(4)jdN;^e*5kFX}`=9Ho#rRLTJER68aKwrV4Hc9lC0SgDcv)oiC$#PpT;"
    b"Rjc>UGF6_<Fbw5wsWd4%c>hSHMP`^4V4jWs#Yg8F`?ezj0pTBNb~|LCCJWf+`*iVuAjus2tn>$8JbJJ4AAM!bXgabz48|v$8Tj*l"
    b"xRlCHgh^E&_1Q==4{762|87z`ru<2U?vp1vK~MA&w9-VM2_vt`H4Vqd)poo^iCpqvYSD;Ry(;}zg+&rDqRoh}y>~onIKPUl`d$zT"
    b"<U0vvnbf$HQeuBdTA#4-ix*U=9*^aghdcx}_0<n_+`bb?cem|p)FAVU3E-}FM#-}z+9JMt+3{$2PX%0yT#oRu6OHz5CyBk+91ZT>"
    b"HTP~CO^?{yQ7apivYGiHiS0aR8zn9Ua}fTX{avZa@_twR-Y#2v3MA5-VSWnSQ@J|?4U?jVX%c7<(n%pBAcDr8K$zT}K!}4$r=3Q9"
    b"?L(4PfDkOC-VjQ^0tUI~6f^=8MVLc|ZbLBwtZFz=kQwAcuGmRI(@!`qvPY9|pCOMbO=$94(_=XB2$ib@Y;~mON;@liGEcDmT5geC"
    b"tmof;P2~$TCDC6&)3S>KX$7DYY1)x5YjA7PKry47{&Lc-6iX#1fxW|gO3LgR>D5sM=_v|dCM2a)2>>Y?u&`jq@$d`ELCPf2Rr>n^"
    b"%PWOP=~ow?I#@K_f!Jk`ubOhc3Mb$Mu%(Gpri|UV+CpTeOx2ziE(cJL2xnp7*8Qnma>S08%BiT^K4bp!L->hiKeJCV7<~Q^f;D~!"
    b"je!WUwPB)fTp7mT_XrFXDIq&ou4mbFNo6jl0$m>RHN;r$+R0Hj$bIH|iEy$g+0)%1mBi^pwyQfY3ai?oarvl2FE^II<e6nM-^|%n"
    b"5QZ7Os4<J;MLJ!o)xm*-wae<hy7~bX<6t}ZJdh(Hh>**sPr1r>TuyiHnsP%WmGM>rL^rl($r!w0PN6)2dTroGkg2JQ+^vBP7Z8sZ"
    b"ZYD;at)IP?H@mP%E4Z*gr<Rj`$*+ZkLKK5I@_mzXAg~weo%In^v-N<MSMI_7#{loFMFu*8`G={PqvdRpcW;z%8~#L2LK!-$4R0Z9"
    b"uhRG^BFgk`TitGO5}SC9b`{w0p<ZN#pzT5m1^LQVo{qfHNIah}+D=wGQ$fX7TZnZ{Qp{q<wRHu#_2!doJGBG2s$sRxTN`UBU$KMY"
    b"1x>o`{kkA^vZ$8(q8>{78mOYY(xqCZSE;33&dVaX*^vxvFO;|oU4N<=^&I5@zVLwN<43n=P{In@8?EM*$1RK;BZ_+JvuEXw7OSfh"
    b"Kq5{Oub}_Hh8^J#-@7sY1i+frwc*IaKWmy4epZRFKem#L!ZQ^%i?pI<g5702brK;Uz{6J?mFCpyOs3#R(r8G_cFU5x37+saY_DvY"
    b"<D5L$4-?%gx}$PoUrn!p?noQj*l}Y-DRMI`M?qlIC1Z!Tlowg;W-clpWcGCAh9@lrD#3PYLz}1~`m1d%aAmQKC$B=w7tC9F3T2>Q"
    b"EdL7oZTo>*45PoY?<RaZPCEimLo*UVFV{@iCj%>W<CGcI%X9KwDu{DN5!_+Ed_O4!;$aGaZA8Y`aSD^b^JYiJkmij$6S+gak>VEB"
    b"H%`@A0#b#L3u7+MsgoRli<vu@iwhJW`(h8ki3Ola@P#gI9v##3gOCFc9UXT;b+7_JB6LU9axRpBQqt6dBpnqG5Jus{j_{qj;kSU1"
    b"rdo2OFnc&2{Dc8iR`@j_YE9631K%0sk6!Ane4!RJI&p1Uu~Wn4tp^2CVy)J$rXxuApxuppCOGwc2~{pi0t|-(d|MKdCb~7^8F&s8"
    b"M+R;l#HlIOug|bj3A4!<6I}xm-;UHu&zj}7>ODBHfonMM^g%!lqQ4@k+;f_Vn7SOMA>S9>4%lcg9vgIjEXLmh%S_|!{fJYWX8iKx"
    b"S*+$xT$-cQ6jSUd&IW4Aahpsujm186^fe>7{S2%r+Td-r!>;D%YEsBaeGjGD`W>_0(bpUKd5qRPsLc<eRVtFl=6hbK1~Lb|UsjOS"
    b"TGf@8#w@SyDlB;2iU#xDgc+`v#=gBb&|{Y`&M43pMul>axZMbhQgG!^=4C$M)9x5((|rqY)wuxu?iZ~XqEn|5Chvz!0FrnyaD_Zv"
    b"iix~Qm{e|z=(NO`rttNVrsQ$b4)<~|)m71!iY)vqA5+WfXnHEDi%21HH{*n&;&2JA-B}OfJVUar);pg+f=f84@86_3z8$Pwn;r2}"
    b"^_~(sqX{LF%{NKV4FRh=FM`P9Xp<!&6so0`QNVWg4$8jFFv|E`)4MvtZ%d7u#5UYxN2k4FHrVCt<gL{rr957fl<MY!Jz*#1aKqbn"
    b"5U4Ti5P?MxTZybndJgii_dife0|XQR000O8gQ9j_Lwhw&WdHyGAOQdX9RL6TbY*jNb1!dmb7L_wGB0vvbaHQBVqs)wWiDuCcvX(e"
    b"4Ztu6L+_c!2r245DBgdBhF{undJ@JwAZG{(s9`8+36O=&V*)clHuwtq6o@5|tHF9znW=RZJzq2HmqUDa4g7tyGYNjR@3SXB3c@GA"
    b"eLNgK3D&F1gwNIE&G)b4^8!#y0|XQR000O8Bcyg+XT!>=?FRq=eG~uyAOHXWbY*jNb1!dmb7L_wGB0yvUukZ0bYX04VRUJ4ZZ2?n"
    b"tytY|+sGBZ*HcUfC_tt%S5h{M){T%lT07M?P7K@4wv`29L=G)(D3YBS%Jwb->{TD2z3N?W-Rr)A-Xu@b@63>t<o^a0V2kDq=bZDM"
    b"?>pzvobzKT;+-PTu2?je(MQdSgqgWy?@vxfY?KMD(}*qm!C=5nzGZ2yjmR=#(jsT2F!O+O-svQ&Sg@qZBU2QaX6d3Vlwp~w!bsp)"
    b"w>}qoo~5&9RnNuX#W!w=PTE*H!k?Y`TFLgR%FC<9me3~D63)SodOb<i;zB4HE{a%YozBtdb@=}1bo~C^2^+GXIt(9P<sb9nBImn|"
    b"kAyN35k*CwSCV(#hRB7y(+_@4o3>!Ui46CH%Vu){q!ex2tBjINt*)0TxrFskolfU>Edt&`T<Y{kIqdtLSSAcMjYxB;LLgd7;HEr("
    b"*B+{iN<|VL6AE4!CTS+a&<~W<MYfclACw3(H+nLdvacAokbh;97gl8~j11F-IF~_r#qEJgno8vkz5u^NLfg|udCrvYPk8Nxdy-G#"
    b"J9*jO-N?E}Pj^`v&4w+Q-G&!39=<DbSw~{?fIzkr<N38$y2=bChT~CFX@YT<712i-<3LVf=VBpo+X6vm{ebRZ5!P`Zzg-^IAKp5G"
    b"_4XQ1T&UC-nTMtbW4TNtI`=?iT7I%8ETytk8p5w2sj_S#Of>ftpDaI2UwLQoPyO!mPySiZUV5)~Cp&EVYO=TU7qRo>wEphx{AOqR"
    b"%zuRtyw*M|6yw|vfO%Saz5}3L4cEp^Rc6GM63?1$<5h63imKFj&}V7V`YPc)Be?BxMqTZ;U|ghTz6o1V%G~2>#(gGq&9L1q=z#nT"
    b"4!9+7O~jtf)`TDK{V6>7K79S>)BO`ZWxry5zkL$k(1QpJTGC{-dFtT%{$LQEj1R-Zy*J|#pZeSOT>2+`0S#Nq!8m_Ce#c_Tbh@bO"
    b"5;HpbW55nm1iJbc`vK0`A_TodkF!iNv6K;mT9P!Hr&0y{h7renYwIDWXZ*YI=&Z+|;^del!myu}<WH%Jb0rqwi>y?@-U_z3;jSR!"
    b"#jMI1#YY9@X>R680eg2=3XcNl*4YXheGPd(=npsrcn7(L%<Feqf8ei)vrc3aX{~>f<+Eqx0i@#!HT2>xtZhG-%gZ=Dm)dx~laRcO"
    b"WNDc9L1dNOSE^851ZyuW>#)9i%ibokRFSZ0)2U5dI(6<gXsxRxNiTz}xR3ya{Q}tuW+{sMgLe2^*=9`=-)<&MNmNsXAC^hoP)jp9"
    b"dLwhUvsQ|$tPn9w5JZy~{lV_E@tUxla4_y%qH$$~fh**1sQ|gUy5(}<O1bB1BbC~}Rw7H2)K<qjoMBByEy0plq{_DKfn{O6J#sn{"
    b"k*Os306JAmY|B3X{7;)}W*w-X1TpVJzYZfW4C}F%0EQZY4cBKchipsrdq+p%+wtM}lusYaguv86n6S#A-m|z!4TD-z#bS|bm|=v~"
    b"+DT*!u(Cg-#e<oEr)Un=+cZaq*=*|F^$_ss5%=E7!uJ2j)*5g#t8}`Q3v^#gjff@)&F-EN9&^w!!X}{+DOrVCr(%JcaYL4qMvHde"
    b"8uLCX?eF*O!vDr2B@>BRBC;OXo5NF8$(voZ`Lwh<UR@`vYx^YTMX)Tj<RZs+L`8nPp$bgIR3u6}pEcBzwx-D(^^);>EHxi49nx94"
    b"NC|4>KLOBl_FFn<Ch~|{1heC54tlJvp(Yq9QE+TqaFy{<Uf-RJmOnVZN5sK*zy2QFX3rBfJ8}T1)qghhNNj3Q(OYwOk4lprz#olb"
    b"OO?N5Uq7b4wg^zuMLttX;h^{V=YLp0tr}PVrpXpzoad`+Y(vrz72PW$BaOb7=JvKr*03p!fl-ikMj+Mf4UhLf>>r=(+xa4VJwC;Z"
    b";WzQvrzgG3L2nnozP1%}#?LNad~<dwljeuhctxRWX`1jSySFOR`-6j%eUzjrrl^<f`6JluFG?jbgh_UA^k&aVT+FnjJFYZsg16a0"
    b"9@IUgKm)Oj>s}A*uCX=IHBRCi4aD^k>uG%o2BL`0*<SZx&)@9Mjm=sYwmajP|5tlndwH|2*dv};&JYGBrM9H4HG2O{^QBU3bco7Q"
    b"HJzSb<0{Bcy8(|9?M_p+zy<dfEk4d{A0skUs78(+i!@RNriz)Wz#UQ1a1gOxJt|@fu??C|W}pA|cUQ_tWf4lBrQN;es5T1nHmXXf"
    b"*BzvZoZp@9y&)tFbt>?(30~Qg@sRCYPwMs$rSwZtKOS{iQYg&K3^CM2o3Nr<US^`Q!@Yh0>5(+10oV$(1SQaNU`<n*va#QeoU&p="
    b"C)B8AJqiJh5j3Z5P7qXY2%4IPUx-4Z!M1^d8)lA#Vdv`lf!L2_t|iK`RCW5@{~YY(;V9AQqgD(7VyV2O8gId%O$EyR$+u5vjW=c2"
    b"v_;b1pyzk32nYS<V&H#iXM`d!m`AJYxUxMQQy{(Q!QbS9A)`$I6c8Z0A0qo&NXfnfiKeC6j>=F0$Uz6mhViJt7@<oVtDS@%7tK}$"
    b"Y)f4IFPVjmQ{h@mBFytaSg255;xbGw!Wg41z1X$?u(=Dfs94~whlFwa1z>9i8@L&4z2ChhZ^ws%bQgLY&8&%(gbCV{QUZ3AiHJaw"
    b"_9eC%&NtE%Q<-e#b+C8(e87qdZ3UMNX4`oE7f?$B1QY-O00;mhq;_35p{&g(1poll3jhEc0001VZ*OdKFJowBV{2b^aAaY0WnXD+"
    b"VP|D7aCv=J`)}Je5dPhN1><6n)JpOrk9BSsph&wRK+yzAF>L4pf|e+ot3;|KmBbzTzwh{v?K-Xv7?Q}l@9w^PkS~r#omQhc7b7Mf"
    b"P`ffqDUJs((A~|uzp@X!U_!I(s$|0OiZeAsf82b?j`MLQRaR5O)L=Lq-ZENdQq(I{NMR@!OpR)~lAS@VVpYu-OOvCw=z-R}+{hrV"
    b"(Z}mgXfCBev~86HfgJD#ylJI^HMMA|(yagfS4%Odlx$E-&9dfm6gF<)vlr4vb%p7_zJb)>?)~Mb>sx$wdU||jKdwK%dwcsg9zVSv"
    b"!*5Ws3UQ%ZRv5w?x?pih4Na?>>Lr=44AXcz{_WSv=`?+rYT2oRk&3J4kt&8iO2LxZ0Ktz}XlEA*h>QyqTd8z7$tTlc5Vk)>xn}53"
    b"T6gTdQc}gkPUx<+j<Yggp*7am4(O|RK@FE;nDi!VCY-;?`RQajdj=T+9RhR!a0zK*D)O3N*a};<&$E;J9tzgh9?zreySvLMb<b&("
    b">_O(jClu78<R=VZ9NDNNM1>PP!U6aI3r+)dZE5QZ(V}3j(a6=8RfU>@EU6W8xzca!;?&mC7J0!R-BlHT@^PNcCYwm-(Ldv;kJU>d"
    b"3AV&4emFm#+V_Wx$@C0W_H84S>$c`5cIwIJ@%^D>Mx6lv8!jyQBOwL&4V6EySpW-8E=vVDOyR#U%d}7h_9dKmqNT+bVhcWwF0QVw"
    b"qSO`U<YdjZjbM6qjy=XXJ{`Y4kSJdO$XnW^%=SnQc8{mAuLzHJpB(+fli&v!vmER(7z|zBUZRHUhMHo_oHvj0*s|<DF7V{+rSH-M"
    b"?zePROA3v_zp?0f{U2dyfL9)H56ZUo9<O#uu+3x{fTaUqdm^M|shHLfp6@8!S3F`hpsdG_6K0~sLE%*#d*5GqBC<&`8u`~GaN|^9"
    b"Ojf*xnY1;ZvNe5uI9r?NVR%`(!QMp=uqQ00D6Gf_rfS;iwJ9{(?k$gv7ECtGsIAuTBZts!w_985X!mg#+IYvPW^h21c0<?F1a!qr"
    b"rvxf_Vd9+$LrPZE@GSApM!IfIHz)`g&@ef175(Qjd~*Li_iv~7v+=b29_?y`@v*=4bFeE*7DrSUoJYw<*-tLgu#!_8Df&os=?@k{"
    b"4Vl*xS_!7lfnn(?C4%NAn$>VD!9d%<H+-So89?m8NnCH(5rcoHpq7TDk&W1{#2RUR5_=K+Np&nWaOyHJ4CLcJN6}7ty?^UWZ8^79"
    b"cZ6!)0SViMn!02Y4Mt2~_+bsog|Mfh?lga37``^3q1(b)90sL<imJI-kVmOX(gK+M@FH>Mg_2)RwosG=MjG&F$JVn3JciCYNnZY_"
    b">qvzp(cpdG9BI*ZL@~(fezvQ2LHB2BjZQlwVTAC4C|TEYJ8GYyI1a%Kvs}@-mXG~jGJxa|B51=1ff6F5fus@=j#zhtQn<fM<!{vj"
    b"vLeilTaQbo3&mUOIwqu)1tG~Buag5Y5V04BF>EV1O3kWe*j~7jE%+VLEOY*5E*n7w&b}0GTC}T8f1Nsr;CmzMdm~DVrG)#a#-DwY"
    b"+^0)cw>Wwi+TUK`3=m@nRM2_j&PU5`Rx;!JC=6+}&^Q=&4{KV-eiMe;%$?P-y>RAb*R(qR@q%cjbN8A<MTE+Xlhmzm*ZXdVJAs|W"
    b"B;~^1u<<nU4nS$bl?TO}X_;Q%xo3i?w%cKx-mSD@&HE>qOK?)humK4F15ir=0u%!j000080000X0I{Q(J<<RG02~1T022TJ00000"
    b"000000Du7i0001NX=7z>b7gZcPES-xLq#rhcyv%p0Rj{Q6aWAK2mk;8Apm^!cV<^F002vg000*N0000000000004ji0|5X4Y-wX<"
    b"ZgXXGFHcibLoG*8Of54mba-@7O928D0~7!N00;m803iSas}bdF5dZ*fIsgD300000000000001h0go^M0CZ(@baO9nb8}-cGBPh?"
    b"Z*6d4a%Ep)Z((v|E^v8JO928D0~7!N00;m803iUZTC}iq0ssIk1ONah00000000000001h0XISb0CZ(@baO9nb8}-cGBPh{WNcq`"
    b"bZKl~Xk=|^FHA{8MNU&iElo*OP)h*<6ay3h000O8001EX&;m45B?SNgEE50#D*ylh0000000000fC2DC004Alb98erZ*y~FF)}hQ"
    b"Xk=_(b#!TLUua})X)knbWOH9*Xkl({Wo#~Uc2G+J0u%!j000080000X06cE}{kQ}G0Co-l03iSX00000000000Du8rN&o<KWpi|M"
    b"FK=^mV=*!^FKJ?Bcwb^~Z**U9a&KZ~E@N<TP)h*<6ay3h000O8001EXtuWe;bpZeX<N^QyAOHXW0000000000fB{uc004Alb98er"
    b"Z*y~FF)}hQX=H3=Uu0!sb!T5@X=ZOOb9PWm0Rj{Q6aWAK2mk;8Apo1j*&}=x006E}000^Q0000000000004ji2vGn4bY*jNb1!dm"
    b"b7L_wGB0dtc4c2}Wo~sYaCuNm0Rj{Q6aWAK2mk;8Apojn(ZcWn003bG000{R0000000000004jiyl4ObbY*jNb1!dmb7L_wGB0m)"
    b"WM6G%ZEtdUE^~HJO928D0~7!N00;m803iU~PJv1j6#xL<PXGWP00000000000001h0p)4{0CZ(@baO9nb8}-cGBPi3b8}-cGBRId"
    b"Z*ysFE@N<TP)h*<6ay3h000O8001EX3}k7)AqxNi<Rkz99smFU0000000000fB`jt004Alb98erZ*y~FF)}hQZ*y~FF)}h=V{db5"
    b"Z7y?mP)h*<6ay3h000O8001EXIyUXCdjbFemj?g<9smFU0000000000fB}+=004Alb98erZ*y~FF)}hQZ*y~FF)}h=ZDnn5a(OOj"
    b"P)h*<6ay3h000O8001EXnIi2U)C&Lr%^v^&9smFU0000000000fB{L4004Alb98erZ*y~FF)}hQadlyAX=Zs}V{db5Z7y(mP)h*<"
    b"6ay3h000O8001EXclKeN9UA}u4o(078UO$Q0000000000fB{*W004Alb98erZ*y~FF)}hQa&>NBV{db5Z7y(mP)h*<6ay3h000O8"
    b"001EXG6kn7_y+(0Wf1@XBme*a0000000000fB~+x004Alb98erZ*y~FF)}hQa&>NBX<}t~Ut(`>bYF0CZ(?OGaCuNm0Rj{Q6aWAK"
    b"2mk;8AprbPX$Erz005H<000{R0000000000004ji=)C{{bY*jNb1!dmb7L_wGB0yuVRCd|ZE134E^v8JO928D0~7!N00;m803iV8"
    b"yNxGr1^@t*6#xJu00000000000001h0hGf40CZ(@baO9nb8}-cGBPi8Wpi|2V{dJ6VRB_(VsBw`WG--dP)h*<6ay3h000O8001EX"
    b"<Uo3TNCyA_XBGeeBme*a0000000000fB{6x004Alb98erZ*y~FF)}hQbY*jNUvqSCV{2b#X>x6MVRB_IaCuNm0Rj{Q6aWAK2mk;8"
    b"Apm6tWH-tL002S`0021v0000000000004ji&d~q>bY*jNb1!yjWMyw(X>N37XL4b5Wn^D+bZjqSY;<#ZZewy`ZC`9@Ze?P1W?y1u"
    b"Xkm6~Z*nekc2G+J0u%!j000080000X04ejB{67i+0HhZH04e|g00000000000DuAS)&Kx>Wpi|MFLr5UWp7_;Zggd5a$$63WM6W0"
    b"Y%g+kZeMeBZ)0mQGBPf3c~DCM0u%!j000080000X0B2nMh}Z!D0Ehzs03iSX00000000000Du8@;Q#=1Wpi|MFLr5UWp7_{bZjqd"
    b"aBW|0b!>EBZEs{{Y%X(lP)h*<6ay3h000O8001EX5RX5he@X!W$P5Gk9RL6T0000000000fB}u;004AvZ)|ffZe?$8b8}-~a%pp8"
    b"c3)y;ZewUJaCvu7O928D0~7!N00;m803iT5FzN{T1pol_5C8xk00000000000001h0Y@$Z0Cr()X=Gt^X>V>Xb}=$CFJo_WX>DI&"
    b"b}=q$b8l`?O928D0~7!N00;nddUjpzehxLO4*&okF8}}?00000000000001h0emz90CZ(@baO9nb8}-cGBPh_VRLj}b7gaLX>V>W"
    b"aCuNm0Rj{Q6aWAK2mphkc3nezHBMy!001BX0012T0000000000004jiVnhM}bY*jNb1!dmb7L_wGB0vvbaHQBVqs)wWiDuCcu-3L"
    b"0u%!j0000803)P!U1!6}sqF^<0DTky03ZMW00000000000Du7kMFIeHWpi|MFK=^mV=*!^FLPvHX>N0LVQg$+bZKvHE^v8JO928D"
    b"0~7!N00;mhq;_35p{&g(1poll3jhEc00000000000001h0WD1e0CaC}Y;!MTXk}w-Uv+R~VRU6*X>DO=WiD`eP)h{{000008vq*s"
    b"HwXX#jZy*t000"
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
            firmware, getattr(args, "pcb", "classic-1.8"), getattr(args, "firmware_installe", "1.12")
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
        installed.insert(0, "1.12")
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
    parser.add_argument("--firmware-installe", default="1.12", help="Version actuellement installée sur la carte")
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
