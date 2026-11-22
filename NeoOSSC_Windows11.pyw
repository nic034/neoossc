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
PAYLOAD_SHA256 = "9db197080223f6e53c53480ec7b80f63f7a666fc915d9954d0088712785ee88a"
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
    b"*&q(?jZjs)LXV5Z&E8%fg}IR8ai@}RP)h>@6aWAK2mk;8Apm-5!{ECV004wU000^Q004Alb98erZ*y~FF)}hQY-x67Uu|V>buMsu"
    b"wLIHy+enu0{)%b_vmg^$ElRR{L6}84wg<sDi8s!qvFJ1eiY!WOQ!EWHmNXdy{j|Wm?d@fMV6oXB*!T6H^q1^8bs?)rN^#H52;CN0"
    b"mvc^4om-uA6w9)%;yX&hIA10HmiTE%GP-01B>_u|j3xM;(x9LrDHtghl;i~qZprHz-9X=A9xuzpFId*MEbHJPUanYHke_mv9z+>i"
    b"l0THRq(nAfELX+0M{eLXq5ptAVo<Tjs2|4Zyc&2%)1pT{@OC*SURH3HEM)~t<KW=n=KA&9w-@h;N36q7pZ@f%b#QfYKE3|^)y)O8"
    b"4f>-YZ+Q21`r-8((c~WSrq}0J7j@%sd~k3O(ugc*vYIaa?3QNs%Fj3*A<cs<UKKG*owEZ1A4y1Y8>a=$h@ZnF?+~=gW;F`>c&7jh"
    b"_@JeK<<DqRp(yC4@T|YL;K{$G5ev%P`;e8iM^=7_TjSZ|9&w!>3Cb*InP)BFu!feS0q(E-;MUILka|`^qe6DBXv+82BeQZgODH_N"
    b"WhoUT;ga(OTibGB_(@rsu)t5$%$}TB4X7b<K&m;86oxnlAO-KO!Qv;QMVX~lQ$-N$#|H*XaR*x>7UMJq_1AH+2s0ljZT7G`nq{!+"
    b"jD~RrylUgdwMO|xk;SvJpt)@w7HqX-c>&vPj;+o`Op@oKoqvz~ROUq-ZRHmC$U5_Z@N`}*yy5YHpV!87#lzM+?iuSB1kF9`$#5_l"
    b"4QDVv!nbG;O=t*j8BJmuc~;Jn7~f|sgN3c*5Wu^RIN{dP%2ntWbQ*^VE&Tj8*G3?bu)mT))^QrKX~tNw(Z;}LbPd_s4tZuaFK9ep"
    b"6uf;>O<($(>88iOwoN#&Z<MB-eB0@D^(l~TiZ?cF;xbNcY!UD`<gjK3PAC0?1P(nD$I*Eam-VbQyjsEwL9xl7YAXcpt{rI;P(efr"
    b"nnyFIY)Ol3Ye&|z&$y8LXP*Jdz112S(in6ta2D)EEt<iChGjzS=^pvi7p+7SBoL*KYxG(u+X7jOvRthnf#$MD16V)m1&x*kh}d2_"
    b"T6)5yr&}ZFXs3an2B;LpBxeVuzgFo~8=Qkh+uBY?XG<r7#QQ61Q#3@{lKCEp#;Q%|G-A!bSlwCzM8q<}hmklXw)Ol1?ZFF>XY2VT"
    b">h{;^3rhnlH(?g1p@812PTuK+cSZd>s=<3#7UJz(Eb?p6aUF)~;GIAxUp9gg8vw_D5F~z{6Z8{a37;T8tF~!6jnlZ8PVJl~Q4jYY"
    b"7`R8CqV@|Yw_q9}IH)hiz=n$lvlC}Q7k-%?(kt<F=RrG3J|-8^%bka2AFQF6DmSOWLVQ3JXE1_$8J;#ps8$pY<#RM4N14B*xtfHw"
    b"2vAI`)<FjybQ6H}o+H>OVSWJy36zPY$(kC$_tg-&^$uD<4zTmE3(X7ka0Vx)RCJO9Alie(LD`lXXW>EXnt?A?vcPJ!1e=ID8MusV"
    b"#vW0dvWhn}$#ro8_l`S6k##-!lz!&(?#X8{@%~dfJUaT6T78-Z3<S^e^B|5bW6?IsJRpVB_p>5LFToaI9RflFmf410hkWDlXVvwL"
    b"jL1_#CwvQhElUma5&D2U_Zn-!7IU)GaCH1Qr{trbl=LFYSY}(V(>ot*I`rh|8%oEQl6N;ZugD$9BZG4dX<~Kr*E5f}W=Dh7V8D#A"
    b"#BOYMm+;vZpJVaU(#~<kl0+WktjxjH+y>|a3E7*XFAlPuu(`HY&US?u*}-3iRCTd!5`^3_&HM1wPvVs7-V4jI_lF;=2GoNYusLYK"
    b"jLXMp;56+?ehYJ4^87iDH2RQT5EX!(CVb$Zh<eZP-64O+0i3m1Az(?lOmmYOohs0u6uh7)@#i^`N7HgiGteEjiL%$g=(KV1-9v5$"
    b"Y`EB`WHbbZ<rv__opjDXPZhUviyp4R0Ro%lKX71Y{O>b&@}mQ$P{>oT8jp@Grw@k&{;h3&8W79rgf7?L_g83#ZH^4KQ!H0(8Uc2r"
    b"#OeS5l&Fc3^;v@YVesRbJGm#MYH)wl-J)7q184LQ#^bc0n)i*@*8JvP11I;_Sqw*Hoxi@hzIyqO#Daas%WFR@m#f_VY;nf6&Xg!v"
    b"KnuKaiYy=rp5gC3>JtkTmD7SBC1t*7xEzKgO3FYM<x|JlhVhb5`&7R)TU_xEo0^H+Grk~Xt>eMym>#-A@-6p!HAuDa_RxL|+&#-c"
    b"sCa#WuU!kMOsQ^UfcDCE_v3t;)5315QsG}6y80wtCpBF7Y}*#8Te?*iTFeB;yqE$Zeq1z82do@j$yh}jkR)cXgOMWZ{l%MiA1;8Y"
    b"aewd0VDlMppAE*F`xbw2aw<#jbS)a@HvP;&<&xddJcldkwV%>tr%MLcl#s3QGII;tRi-IeKTUn_ieuoXE0z&49<5LjjcOUiEx*N^"
    b"jRH6EBoSt(Mi9S!RBz@m8HdU{oi^^x=KH<EAYr+<H(dIlpqg%FUM5A`O<QI3E~e{gy!7X^6SW$VvoZ_5G6e2O-6JBD3puQtKw%$?"
    b"+x`t`=yd+k&+I#NDm;rcKA+NNOVg8(lHUdFBQS3c+ME3H^S?Kzf!!#|e8<FxKNl1jq%~(1%Y!v0HAeYC5#PndcGuZNa6F6Y5^;|j"
    b"2c*Pi%9WIo?W(m*i#Xwdy{7+7!4AhoH%3kmodyheJ(ZlL(Y!)IlhM0N?(!<(s$z8Rutz36f?w{?X-pN-n<!2a&ziAffw!y;^n{)n"
    b"gc5^=RRs2r;(3`-3`nfGr|G%Pq2MIc<J_)s1$c%tKQoBub6Z3D^DGW+fan22K|}qN!yFIRmKSkwyY(!(wq%?O$ve>(%+_$9pJ%LG"
    b"8Av6T&Vf7Pm(}s`p@OBpD+@6Fwl-OXP~Tl%TJi$o9oO+Ra8xi@$3t(YC!@*e-0FzTnIDYItrsyjY`_ysJSm~<*nFPQF6#Cy!3Zqt"
    b"bXzYI*jq|iN&GB(_-_!><d>iSgWn5yc>UoEf!lrn_ZNbutIP;3@C8_Zx%M+k@`o=84KO^JK77gh`o5J}B(Bs27sPF%nAYhhjNO*t"
    b"^nJLLmjP=A#3NB@Xz|OF7}*cNR@z2qOQyuByz=3WldCgUr{Er|n;?ILBal>K7-GIiu%}o6LxJy~dxJLc)~3oJtBq0CvC}aj0KWjd"
    b"0|rV8<pKYji2sH3JsD0$r$dadva-NS2Q;~p;i=oTwyE5~PUxc^f&bjG_+LUFyGOI}i4MIBEa*3RYP*0R!SZ_Kv`3CB(38RO(d2js"
    b"=sK-X9f1&vmqO73BOzB=&K@@10prfkVt<xUud*a<AS(7f{*}<Au~7U1`USlV&-!qC33u4=lA(R+z~-mH0y81$uO(ktv}P#33x(MA"
    b"%`QzXpz%1iApu;qR{USHzf?f3>mIq^S&!m>0ln7BuCA4p9!_(mi8ovm8@5Mir#Jxbv0`HhRWcj*a&TS~Ib1UWx?qV2(sazkz2y@t"
    b"20cGLzqmNE6zAQ5(->2XZ#;ZqEiXa9lCj5E%7kI~G4YqP&=)b!Gj$!Qd?gXa?8`8dc#&Zk4Fw$JK7)t-UHj^4`wH9I#alSFlC3C;"
    b"g9U2kt5@fWi4<$DTY?{eJ^_Ztm=}EYQy{Eh_-Gsa4wj3t!c)3BV5@B_q$xr5Yulg4f27`UTzLTCW+W|@HY?)<oS-1&%V>0phzl+>"
    b"&Wjn_$fdRgvXa(O&E8G+!F#{v^K3Lqs(9|s<5BlCbwI<fyCbzX;&NuLfi3+ND498T=xpodM;FZ<{uyjW7emmn)=h0gh5ZGd${xN@"
    b"^8UBq-4K}3C-40rKyN=LF4)*^_rbQ_(6mJ8O9_2^4lnP@yNp}-h-P5w(UQY35|)(_*TKKp1OAtP`WJ-$`;{X8yhXfEK&QaN3g{0W"
    b"zJ#z60DqZ0{1@;kS@>nK7yiE?{ByQWC5BhKG2~@@=Nr&xe!ds@KO^ufp<EI8O9Xx%FXOc2aKY@MD8WvF0L3|Y>Ub86=U#U#XzrKr"
    b"wHNEZBG&iFq!R4}(Y`F_O9b^*yzOO%83Vs?56*YL<0$!+UE*{R=SPeIa|S>>8$`%BZ$JxNCG$h%i$3|la82Yw@ZcUifB|?0af#H8"
    b"#C37bv4gGzRpXZ=g?kNrX&YGKc=$8inO1<JmKKa>CaCCo7=S=&LmhzmPK<0SSu%qoJX=XshRMUbu9)cIpN=SJ9I1>}owwuZO4$7r"
    b"EOZ*sTFrw8+9Nio3fz$`4?u{=UGY;HEHSR!8fG)J(4+ugj1l|7Q|e<*klJfi7B*l1u0WEJHB_JWwMl?;+M{;*#-IR4jya*IFHZWE"
    b"NuIP&=NJM6jgF}j-tIX1-6swAxsLeJZ#fbP@{Ku2-YdA>kF4jvquXn^>F0+SD!WJP&oLb|hOaVKFi`xq_5GXa`Nh@6hl}a=uiu`("
    b"`<~B`p&r_rr!v}dkO)I+Sr5$~iVPMn$<a<(BznAt)m>6QN1JQCv3O7(W5DA&+8}Hq%o;*(b7qmnL2g?--GRAIizlRpZTqf54l>48"
    b"`<J3>NSv9GZS!Q(?Q56Y>LaRAjz{BR@HmgOqRX`H%Jkw@XwbTpRdXKc>|v!3Ka)p!dJ;vy$Y3+4eh3(NJhq1Ybb8jL1p1e?>ttc7"
    b"#1DW~a^<{MVDbLzbS-I~usUv6F;qpnioj~eqp?-M&r;_rPFJJ9AJT+kio#D4GxI6f@;Mof@vbiU4PW<`TuG?Xf5&nuKb<Gk1~+Ob"
    b"X+0b&YVk?>_3p@xT;t;TWO8&onVf1w?SehwK`{Y)Qo*io<D>B?9Qp?AqtV12`8sTtuuS@IPfntlJ079cd*UAlr$@*9F>u4^SUiR<"
    b"Jv})Qk4H2-q219QW1u!&11eEDmDQ-uo$B$!`UB)0ole5hDW48|G?SE0qLay3v>uO7W@9QICnxl1u!}rxpf+6tDp56z_YBl^Pi&c)"
    b"ixj)quwbHW;uMRe(E2?kwmc#C#3A2)%Z-7YXv~{2uq8`5)yBEcT<7uAcX11N<3N$(m(!laBe{h`>JERH0QuE)h?n6bEmW}X7H)aN"
    b"G4%9a6{@6SHk`RGuiBjFo~}dmA}(4?71v0eKvRrHgk~aLHrAO-Ij5^`qgFn0R(p)0hBUn=3fHQdyv|-#)20`BXxH!kip_`<FqVb6"
    b"t;ZnbL}ZOh(eRh<=zsyCjz>HOib~CNBy5ZXq!_14=0Ik!>d;&r7JRsS6{~;e#|a+AbluZl7P6kuRRkZB;eeMy@-|60Z`5h3Tu?nl"
    b"Wa8h45a>Tf-q*%BqL^}gVl*!_cL}J$&EmV!ulYl~x9T**_%6;_Rxi(9gBs8f!lGQR01QIyg)wT;F-oK9kBloABlY{0Z9&TjN@$2D"
    b"rc;BeZPD&nw7q$WbZB(YL;@Z)0V7BSywS<=btC9$8wd{fP+y^K3~-3oWMNDw?q$Z#{G$PNf4);5I?j;9;9qV8`R=?Rt|<3tOOsmG"
    b"i>ADEBWgAF^KzE^n9j8&sCp+l6@=->nVN<}^x8-s4@uWJ7&iu!vxq~uLF*b`7GQ%Ketf~6$U@rxubXI-v&57&c!6E%Q0&#~JIoxa"
    b"Lw-Z*-%dOy+Rr8o&4hG+QztAio7!cdsyr+F?d<N_ZIx}QGbtfBoxY{;iV7o@U+F3|*$uZ&w^Y!>qbQmMP3SVk(lFp6XCN&fdJw$I"
    b"Rb-4kegSA&KrOp1hBbJO1MK5DBDe-eN{*7L5xdQ6s;9wk`F1&Dcw>}5jQJr>3tMA9P)H|u(&&`QA<mDLR;@^urCf&E6_C}@OZ>up"
    b">R<rXkLwdtwKa$YYLoVTahVPbrbx8q;V~)w=6<6Dcl2ruV7=ryT380gL>|8U^7DUM6(5+{p=!EF4Qo6p^hg-z+;wX(azm9@B{I#b"
    b"8MEw74(lxP?=%h#nq>C;txA#)C&x!eZYyJ>yRu!mFm0o*vxhG$@P~N_H55VhhcEo+VzkWm>|3+$M=w3M<$WIWCOyK7P|oyPARckE"
    b"wO;++E`CpD7k&m@E3CqrWw$^^2Hv|Zwy<a72M;LpDM*kYQj{6%@`w<mT2KJ0x%Dx$s?u6CTXYliypK5C3Wi3%Dox{GxT}7SZC?e9"
    b"1;`j9D>55~JGxiTLuQW=#2rE?V{Gl;R-gvy656U73%9e~FEv9;-!)0(^=2|ER-0592yP)SZf@3FtrsykL5TDb<$@ajRHa2?NB_dI"
    b"K_2C8x~VBA(<4<4XnP)y5MnNHje@`lYK^IGvZw;F3bp?e!(UC|RHx-4)R{RMSc2;S2Gif3w}+xy0nB^i-3TX6a|$9MfPhuRDV?zX"
    b"y1q{J!MT3A<qPhMLS{##FrWd$A7Ur?IK#^A3*_sH>{8X)(3D_?E^jDoel@5LlUKsFAy;)1{FtJ;;_kChVtw~F_j}=1zrLs!^4CjX"
    b"03yNdFFGsf_H0zE5N{8Yw#xGa&S%8<J?@@8sLlAHupEDr&DiNUw3lX*x60TY6B!-H|2NDzX{^c#+~bXy<cc4GbSNEDjqY1D|23L4"
    b"T++_$+R&=hRvfy?+5kZKoWt(PyQ+Y{dSo4Xqnj1=N>O9vPS4OdfXXQnSAp(<JA5u)v1n8#s+(rYvZbF`JHS=iWLNoai%Q8Rc2%}p"
    b"3qG8~K)U^y5vBom*?b~@;1Ax0h=F$<nsBtfVwjq}d+U`A5RWrfzb+)u^)r>fAQZ6wfLb-;Uk`z(Sj|3HMtv%sB7CYnDq^RXrhgi@"
    b"1iTdMMC`wewU!FUbiIIE=WAYD1|sBpIyelt!`1=&UthoJy2<Y?p07qVgVO5wx?<c$R~_Is;I*#ZUA?9%&^K75nx(o^)$7f?Gyi8M"
    b"62DA?1ztJ8W5VmlzJFMP_f$Woz<(=2{UZPpZxI*ZG+S>e<5k1|`#+@eS=|0`c<7hvlBp8P`fo?7GInvdI#W4QrF75mPGWN^VGLT9"
    b"`f^eOtzCDGu%#cT31chSDvKUu)jBr_2mc39O9KQH000080000X0IFrt!tenA0AU0G02=@R0CZ(@baO9nb8}-cGBPi3b7Ws_Wo>VA"
    b"c`kEyg;QZ`+b|IQo?meb8MC*zagufGk_N_F7=@OW1;)SxqgZE0)R9t2ZZKp2eUhy>_Lgn}W9#1O-P67EXaviL>mR`_OOPuJZYXli"
    b"QigH{UmtFR=~);E8RSHx?2Sh71vliG2}yEDM8QpTN2FFDQqUU&rA6`xS7nk5j&SoGk`0kDk&=`^IIXu*Y|naIL5m#QxYq--7~d5d"
    b"qUkJL!MfCloWx|<fyNf2M0dlVY*bQ0sYIpPkfcUV^4Q7#XtVe7MD||R+2#Xz4TwTlJeawIPd$HLA;-`bw?dW>g|l%unXX!JCCnA7"
    b"!zAC6Qo(0$Clt~Q4>f&QW5#%uQwd7Jvnu>1Vpl38c+9juLkSEP5YEl(65h|N9fNl;?w&YsHT{g(%6E#RpT{o1<jpz^e;ER{g3CqK"
    b"<LKh8VVuE*yApDG`VOwkf8N1yTe`-ad4oRLxD(>QRvq)yW76x4i<zI!u)N@I$J@4rAEqyOD3Q?E9%})0^3mPN`MFc5v}8Pkl;x(U"
    b"Tbw%qOf&Oy{B7i`!86GV9PIK!5t%8k&rt}al2|Ajr-JLnYt<h%e7+BZ)EJO^<016#m{PXd{c?E)Szhio@a_Jt?;l$^u<DJ@jdx%e"
    b"I@$hzoIB}T(+lg+KYeR5PdfJ-P)h>@6aWAK2mk;8ApmO_W#eBI001gX0018V004Alb98erZ*y~FF)}hQZ*y~FF)}h=V{db5Z7ySQ"
    b"aK$`pbK5wQ-~B6KU9Bxev@FSwIDVzFbD6EwCcCL5liR9HPDPWD#SKO3NJ^I0(f;=9#*287(%hG0&BP=gjYgx<FEn&|N<M%5&wre}"
    b"Pa>L?^yFPkvnrV;w74dJ`S||iY%n~@i<300XmRi#NfxEcn3B%dyey;9csz;nGMNu%9j#7Q&FMTZHdt3z-iGO8UL@6Qey<fqvm(!O"
    b"y<}Qe1r3cx31ARbd7+m<t0a5WOR5?4i|-E(PEX0l1hAt~p2Z|e^XLaz&?3p>k`(zei)l=%oK!PPG8z`NtVoho^pO?=^2?i#qzvba"
    b"l$Hdl5LTEX+zpA7$D|6=0r>(Q^JTSIR^;RR_asz<lut<&&9EQI@_CYlDX9|p`$*<_Ow)3302q}OT`vl<gds1_Cl!en%L&Jh+>x`F"
    b"!?Tw+zGfjUCyQiF)4K8K^5SCn%4nUH$zul7!`4qpT+I;X)p@`QW;A)6RZud%JZ~IhT7+|2kKqjaLWBK61AB9D086rrD)I}X#q$Ay"
    b"M}g+O10eVsnqt*Mo~L96U15}In3j|mukr-Yk5^$9(QZ$G!ACSb#J@MH6ycHn9j|>Yh9Re9Os?g}iB`%xZV$FKx?hqxZ~!bhz7&4E"
    b"Vcg+*DxQEuz(l~3P%5WYX5pfo<w#sn31wASV8KwEZ?ViW<OelnbF{GP)_k#vQraVInKUvaQ_?*YV0xsW)w0Osm^E2=uW$)$PE$aQ"
    b";uIJ}AO}P2#(*dr-75Ua&!1}YcjUKsfBOPheR%T^drW{QI@b_I3q^kg{zU6F>XAQ@u4vPTPq{XdB4=ZyNEFes?5gj4IxT4xaB4n*"
    b"IH5t^con8g@vW1vCZ5_K2?&8Tkc5K+&Nw&eamYaHU1g2v3CpS|As6*E<GSHZbDxpw)7a{kT&hNrI`{XaJGzAJCfb~kaj(}SM}jF$"
    b"P_nOLNw@c<zxVc_32B!MjMP|rW!G}{lN$s$ny<o*)5zHidgT_ls-)&n=f0ujE@Pv(gV<ZO4GoY7ek|NkLD%F@Fm`->4gEpL(+Mq#"
    b"yy$j*%gW_qkrx#z875I+FIGjKb}SOq)Yj(8iGB|vnj9SwjU!AHwC!Eal4-@1fyp1{U`mWhmO3K;R-&fM8KFmRZ#g*Nj-RBi<_jSC"
    b"MQe6rA=O6ehIR7I-I=Z?T|NA?wdKyxC*_L}1c`vl)-4x?2BGmIEdyBnFe}5TN`ST?yf^cQJjLSG;->Bt7Dc$Z1;Pa6;+`xDx=Qk8"
    b"`TTq`3W)jtcFVgdkyAz!CR9pP2?3eX37Qq+D@`)`u$*cwZcI6thGjKL3f9N0=86OGUQw>81;}tUa=x=X`xh;8t=t->czl@5!V(qj"
    b"cyxI=I=dWSj+WM73>P^aOTk6q0@i>|1pVaZ4rE0<!Kv283*eMu5>rzO7@%MUJYcj^p+)%;clq96tHo`^BQnj?m=-<7C)a$<ySyBf"
    b"Pv?{s45D(?33%TmFR!m3z=kU}J(D@~ZmT4w`6PrLl4p&*HC`5E(Lq%6xP)b$(t?7?!^pD_B$&SeWwqE7h;2)-nWMHp)F;Ub<RY@l"
    b")uPub_QD4+E<hmV3z{LlB1)zSn9;i2<70vR=&-(vGQiCdra?+qH2pp6)J+X!^d4w0GZ7HLNZ=MggCLA!FyqVMVN(G{43&UMEd!*S"
    b"4nkW8n*f+Sh=)Nu3gWRjHt-g2R0NN~gR0xs7Anr9Ynl_nD6x$Y#9Jpi2*N6fNNs*|hK*)n@q%Pve3#$81818Ou!HM6D`7p^+lsv{"
    b"!XivlFwJM?r&Sx%PAw}<Ge-)rZ)^hJQOPp&r3K<yIh+puJr0iX4@X#ZuZtyRx&j>5{GJ`x@SKtPzz&@smU2g%e&-R1mz723Hp`F0"
    b"U<;I>N0Te*1#kx7M2PPr26zyMRX9PeVwT=|JQ~uWNxDO9211YtWauTo6_`VP9G9R7L+@hiynbIP4A)cyjK;%Zgyy=5t%Lq8VQtT%"
    b"o&f|OTZ|(Kn~XtgvfeQOAE=Ugt=}j2<a{_Bx>L8ew#8E1O{u?)!C#XO{_TJa?=ZwW?!?%G`!^V_JIq=^fi*)@>efbGYo&NrHF=<W"
    b"0JqSSUkCt@RIr}#-=4xIrjfZRwzc95i+L@}_vU`rRg{jJrIJCKcMnZ<jO?m3F?{ejZOTbh6)9MLV{jLa{G>1+>^ECYk_@4+bp?CQ"
    b"WVAlmwlADeL(kdyrZ#IPgQL*&i6B0jAe2Q+=K`5&>{!;0{bG6r=C-g~OF5toxqASQ_hTDNe*g!^cCM8kVwNwf$y(c7vTS3OsTqKh"
    b"6jk2!mm5G@F~BUN;rOhl?_aY4xTB+C&uX_HZ0I^3dX&jlQ!C1xwAR7lFVv&$oaL$)sqfd?`$l_bVKIjx4Vx8Mgoh9CZNvQQ@o>LA"
    b"_lNeAm+83CY;u#1;)Gdwj=bjP(At*C%;p64z!kmptax30h3h@OxbQBw4NhxmtTH0H#z+wo&7rh5&Dc9nmk!p(+qz!kN3>GtlkPTh"
    b"pMosHYNq*xD;iaKaf?PAxP{ESvfMuzjRj9k#bJlFKf}NBGIo43rV^yN1h$=;Sk1~jV7<SH)S)>dYvqU#P0BFsU*jy+0r-#4$seH6"
    b"oo&XWU8J7JHF1M8tT|J+A1}cS$2UGAatC3|Ca8&Re$Rk&3`^dCGhiF0%L&Z1au-}X@mVJSqTOB-3WF%kOQ?6N+4f;=_H&Q;re%I3"
    b"Usd{KM}`#DB9P2%V!wWR^WiPoF?~^>@sKn&XcnjL5Q;Smx=1$-GwX6hK%v7nW(|92K!~^I34hfmNaCaf=FDJ|(6~7chL7APU13Qe"
    b"1yH`AGz4?<)rHwvZ6&S!Sn3H7B*XKUe$9%pU(aTfk6?<hL=tsPCWn`^fDFA6D081$`^q)`J*J6J(1H+JA!z7^UB>slT22wuz9VNC"
    b"5v;qv5HS1oIChkf&H5V$fIb<@Gma=<NKM?g^h6om*86Hl=W$bKt6#q_SJN!l7Pc=ILBN0-zr0rguvreeRUA6(V;JyAgd#pvC%CtZ"
    b"o~|?0KK}6G-QW2(uALmBY%aqs5#{?hC3Wkr>CC<+$NzN<PRQ}6<DPFU=974&M1A^_l~3|m$rT5@7T@Hg+a$u<bwvw25@keS2cjTG"
    b"{>fwlJBuyo|14=)N%<hW7m335-~g~9^DxP}_!1V6QNW`nFYsd}DUNtzB{^h=69SAl`KyYJwt2pSsf5SdY>DRcFpJ+5k7bvGW-#p&"
    b"HFMo356k$GZ8c#U<jXY0?yGNS-<`g?`GC{MXf`%I|8BQrDnHA?q|YK~#T(y|PL`iwQ72%b|4FzS$y%6e2b3yOxYIT+UDIfZj<+2A"
    b"(m!~btPsDtIS%j;R?!RwUtnxcuSDFihaPKVx?O7hGG7+p%CZqJzPD<A-JFtq2$}~>URrehN6%XCX<oqU196VHQ~~DaU2U1Eq$P3?"
    b"!MI^*EQI2Cj`{$-`))xoPoMy4QcWTN%j~@u_g&T<ObN6h@~Qajxv_)h&G9Z<g(+BapZ@aa&jMpxPxATP5p@>I$3afREj&I~hc;T}"
    b"kXNF4{?qGY*&Rl_!xaMKCFActMTfKzq*+k<quWCcdHeTY+a!Qzk|d?sV>Rp844^nCnTL;paYpTo^MU1@5T1JS{LEW&D0s3Wb4a+2"
    b"-equM$)2}cD<&#(SEk@)&4g8mb7S8V{N87ZtTp2YeQM$miUr5{oW{DCklu#SR?phTRjpaDUo;pj7W0mVy{V~C%-3}&^P}{~_@y*U"
    b"-~)Jgp?{*5;-3WtO+3j=y9g^1kPyX$&#?}j7IwjtEbw;cu`#W?__iAJkhf^ZquzMV={7>M!s#tlK0ghBdK6GrUlj#%yHl8fZtnA>"
    b"mT0kjuJd)k2;4Fc?%B?g3CPt2)&WJ0_M>wsu7R4`#6+TwHE`E(!~e+Kq`Nu|2M^KmNAN&kA`_vBO<3B|r34$GF@1S2B=cnbytRaA"
    b"eYU}1!Jk_>_zhTINl$hCmY}_snA2kBgR+J-=U0{0UU1#h@^#ta+I+coeRb9l*Jz3ATQIUXBCLx!Lt9-HcGIK)TW?A+Wy`?A$_Qeo"
    b"_@4d+2#U&HHMyd^61Y!z_TrnRD~S_dJg?2ubQ1cAP|%cyC7p1R$4)e3S)w}sTw!J!=S^XR@Ps;)8(1}AiD|ZqXNdz(;CW2ssk{d0"
    b"`Z~*>bk={GCBU5BL&M|&A5fUEhAHF=9WYx0!v>tm?~JMYA_mw=qo3+}f2Wbv*AXAzs<`!XVVc_5#P`H#@!5KDNBhWsaKKimnkD6g"
    b"Co94-rIaovs6^7PwjzCVF|#le>5L^$e*pVO%Nsl;BRpu?8Af>j?(19E{b-5nqf2opC<@D9)5Wtg$l$#lfd@3-qdfM|)Acd1U8`I1"
    b"9=S`T*p#h-1~~wN#51cNd4M(e(cEY^i>-%9czD2CQic@kx(}}yA^<$q(b>f@z-kMRSYC*7J?7vQp{5xi{h3Y@Z?N?2ZR;fKC|e&H"
    b"36FPC#^Clez?d~USffS`(>w@(Dv}aAD5w~EM39)f$w7)13Ocqx&}PmjKBuQF4VTB!K7Dzw6eGAJ0EPKFETx0|l7~<Z9t)l{FMuN{"
    b"upjK_6x!Gz`6>5P0?LYK2ZOX0>IBmaz~zbPq5_FXGZN=GNC|=zyuO&s02318*mU5Cz^<A;%*aq%ESlC;b2qA?wCCeNpM4@9TPI5T"
    b"wzcGH(og5DGZ%aL7~)N0ygusi*eL!|u(jn{dQU}~c4ciDxj_A59%)l2#<gZT_Z9e4JeWCErjQr#|IL6h25cF@6(pKgmtG=wufA>U"
    b"S;!&R-@m(%O@o?)I#QX>&Fz_$&g1GV_IkmN_nO-?L%wc)=@-Ew0MfMH#^9d8oB?;Val8om_?7%2O7AAzn1?rDIYMCS)tCmvPMY-e"
    b"7zG;MyLzZoOcs`e|JDJXNDAiJOAX;{`hB)jWjFH7-HsdPc62u^Kb!nXPxrR~Z4Yc&`kBEZZ&+@e4DOZWpG#B;6t)OO8JiR=#d}eq"
    b"Fy*%>kO-y-Wg0{p>cYwwiICz;=CF9|G-a<d=W`i}=ohYw<914ND3!=$9Oy$7jK0MdY6x7Gh{iaDUq1dOl?$7Qx;+98b(M-p=fkob"
    b"_&|L^w_93SBq>?rJVVummrbHsm;ppVypWCM>Kio&X>NNnwDB=L{g&;~q-^}Wq=9W3S+1oP696JL8RMZ5YiMlfP3UUdJD6K0w@p)$"
    b"x||flxM@1F(V^y2_ALLho+?K8{R1&L2A7Ip6pKEZ5E^iGmqa4R=m^G!H``2qY8#WE0r1>PVx^ij&%ip4nup~Nz4JrEnn*n5c=s&v"
    b"jv3dm3uWmoFB~^AwGN664fe$7qRoT&Tb`Xf<%LYw=Z8N&=Rtpj>|k96;=D-Wcp?!G<P8<`#HF3v@X@m3Wy+me29b{#4|h=j1j-wh"
    b"7Jib#%paCjh52?uy2JyJHX^}_%iUeDO6bVhatba>{=}t|yyu2d8g{1R3L_8MhU=F|pCv}DJ$Ww}vA$}GSX)mWz;@FZFf2aYv5+!C"
    b"v5T653V#K6olP7M3Q_LElAu$8@}37uu<~)qE)|w2={K;Y`5_I6#O0!$J`$ta=RVX!9!Btj3wY4X$Cu-w>o_)nJ~Ut(4*fnf5Onx8"
    b"Ddtaj(Q%rjU}%<X*R%7W6`tfRXjt(JA>ffs$!Pbi@!1vhYVWHD*lOAgulA&kUvlaXW8R-K)X@%6+rjFr4k$i8KRz2WgxFO(hNX(4"
    b"0JmNozv64zka+6Bh6f?e==jz0h8tcLT2XJlj%1+X2i>$n)7*!om^>sE6ZQz68~?*0n*YoF_7S_cB%mDL2~DftUfGAqgl%i*3Hy?S"
    b"I{^X>giOSw+`ZVvdaNX2ra1H@U*n+M$=%&O73=zrAkYpL+DAR;>Joh3$wSDa2(`XcrG56wPq2ROCtGdhb1%=q++noxzJ6G?kDeAL"
    b"i7<9}mX^HI;pk3Wn;kNpQAem6-GWjucfe@8_NPArzMe3`j7gCZ;sznw2Hew@b4&Vt&&5Yi&_*~k=-Ht^qb^wA7$<|$)v>)hJ?_Im"
    b"gbN#lcA%(YP97*SwAU0cl98}huU|j6<NM1@nde4*1HCQtRvt}h`DQ%PtU=yc-5V3oUdjBkRyh2|kao^x8$-<=2}k_!&OT)W6JH>u"
    b"*NGyitVh%9RcYIP#SozinALDV4ybH3G0toEw**eL8>J$9w@w?q){Zlpw~2F}$o}rpUagY+t%99B^fgiM`?_3i2~w`!Fy6qJb_D-N"
    b"La{Pzj3Cknd6%f)7kbCISK1Qj!1Fu_4c^<f;s0~^SqsgyMP}S=1?GwSX>TMk_#+HXYC}VK!A*0}Jo=W=WljYA*+qi3#i`vHnIs~T"
    b"!!ZrK;lORrNai>&6I%BSXP#NzcE>bXw{xpoO#R*5y~cr9*N2*?zvI4+eB_QYZd$j^Lc2=cwMzcmxnhH|aCG_d<;%;_s|JO^tUccy"
    b"k^0hAo9tHjt83xSQm}4mT^R4*IhdmsY4EOg2}bP~5Y(IZhf9pJ@Oa5D{qhVvqiUW+g*+#}?;2yd2@d2$OM&POn6uio^U&1M`KPy^"
    b"e|!IhAD-)hy*jJb&gkVttZ)4{9=5Bt>L&qgAl9z~*wyCc|J~y#J~UH;VR*coyeyl_$E~pItAA#9VO04F$5yH0?6z?<BSa&9eUw)h"
    b"$|Jko6w!Vw!6B}@3+g87XLD?CP-Gn&A>cc-_Ns|=nfl;cU$NMx%_*wLT-euS2zJsLA7l$tMyUGF9q`j>*cwNKg*MGw=g7@a%+SW#"
    b"!P6`RhHu1O{36cwV0-YtP)h>@6aWAK2mk;8Api_yX}=*0008790015U004Alb98erZ*y~FF)}hQZ*y~FF)}h=V{db5Z7y?mjT&oj"
    b"+c@%je+7#J8fDkb+H#-C27B8!?H1P;n(pBaK_JKy9TSx$FDWbWW%J)}X84xmwgD26GsEF%I8Q3S{KC#Zz536?ccS36;t$`Jyl%x("
    b"aCyw$e0ukAel&g9$cI(la(Qpvl-r84MyX<!rdiP_v1Z9V20x<SY+F`TU(=@(Cb{BmR!`Ul09lc5%&6J6lYsgnogYsxS=((gd9?^J"
    b"2wJHLJv$X*Hj;OOUuV3|7ZnGJb*Zvku6e1cU<)J@wQ6N1d0tK!ziETfwG=InXfNh76hkk`%Ti8QnYVd3yvD!1MYx8L3myun*>rg&"
    b"?AF2fT8~2=gqus+Mz0#|s0#BIFxdMNNTivloyv+<R%294o~br(x1eD+OebvBWum4B9+Y{eb})}Q>9gD9GOsFL`2+0X&2jb77T&1%"
    b"+#EkVeK+aCN!fex8NCwBvYQ@aY7x5#Q7y*wmp&(3M01jSdGGLqu-8IzR&2IL^*Exn0ao#f7j32rcFGcGIH>7addW^tSvoyfrKw?<"
    b"D<!UKdzi4qFMsgB?bN5GJ;#UxVGOmkcA&ohecsL^M#&9#S|ItAmD(7zm5Zh)jwrB1t~Lz>6*xT6#IIzG6L$5e>N?*k_RnO~C|+K1"
    b"9ZU|{f?tW6D9CG;EV*yuOCN_np@{6)Q#LzTOi%h0UhKUjR(2#f=%GR6KA6`f;}wv9Um`RAj!+g5li}N&^@n{at?Lh0_(O(sbry=I"
    b"IZqE()9EywP5JaNT8BT&MzTcIEx+QD2{^0i2|Rvfk4|VN*w1V>TxEAPvGGD&9-_uB#81!I&&TZ9B?{}Ks)t9~yl0;}RxbEWMv}<9"
    b"6-|xSX%Y|q9AR=1i8h!CJCX{lLnPKr0J3SaA#l+&EvW+5k|xsWW6;L*aN;>Hwkq?<B=JLH;E*udC1^-7SjYY($O+@TQHaD3drVMG"
    b"Nigp7AZ3zx*2gUaeFk2(v2|L+$V&eX5?92E<aDD^eq?BgiypBg+*-xBDD<L{B)>&ge(Y0Y#Fq>y@xwg|Qkx_NHB95R2zNRNobc};"
    b"V}}fd{3}z<vc1kF2g9+4j^I|Tx$MD!372(VIdIHrnS)sZ>hVG8melKjN72AGs^WZ;HA%R-TxU55*VLKPVv`cUjy0nYjrt^PAAzUH"
    b"l}cuM)j0FTuI0MiN*;|c*9UIJ?Qc7H>2h%eS>oHG_ecWq_w#YDGTp;v@EYHd$-mNwID3)BN^Eo<{qCFF*V4u}#*E~!)^Ewa#ZXg@"
    b"^U6gl`CnU(VK8D-munpq8(Qe5dGXcSArT*%O5hi08QP}!$`(y7OH;?fUP6JeEQd^}c6G6mO)dV%rJ^*_u56*iOLqS8jb3%+iw0dT"
    b"${VZ{eJufVECg3G_{Bmr!@6<8I+%AfU-Mke>;NF0h3G-Lr?jwrNxy>7`(uJKP02}!S}BWJDUY}{Qh|W0*&R~c(r}^)?*dAYxici4"
    b"#&;HPQ{InNLAUmWjRwrN=H*8=HsoDM-UZ~59KN<SwH!4Dwn3Or*v$@q0k9UTfI_gs-xU7<vf8fmqA9}?`Qj;ZsS49lLC>+e7G=8%"
    b"NC0VDIz;Qvq|=X51D9BI!c$avp&@8znow7yFe+AgeHHDk+W<h_5W!9_Xqz^#BC_X(Y{R8!$`GY(6HwU2P(reXVU&dEb*{eR7WCW="
    b"1t7Su&kV|z$~VIW01er|6tx16PCrUpnVXv0b#hRe-Oipvh>LaP)uvzm?qqazipw9_)%u(!UN2@9>|ZqXQe0(ivteeqUPEF0?W#=p"
    b";vFC(NnkvQ4^x4yb|W@62ly@w6r5g;athLct4aD2g=NehVWN_2EDN}%DrUbo8oPr4UAZx?^(Pc!Qbbj)Uo-Ega&lUGT1`SzTol4n"
    b"i%9#Jxy8(TJh871nZn$x^_bM5(gAMna1rO5UCjArhbtp!N?_uM@yFBREaassk5d)WJ4i~PG=j|u7D>~A@h0}_iilU*&mlS|dK5r+"
    b"4!R4VWUg)$a<`E((~jbj(j-8c_Qb@_(bcl#wI<Q_9IYqYZW23>GdV>5r_lXnOUTtNwy<sxc=4x~@BY=34k7Q)em{@ATf4RIuRMp("
    b"K&LY+hSJ%SOQe6}fwRZQ&j|Ly!!TnY=#O&^Tagd^8)sb_GXLZJzaL%#)MP|Wr9qtsy*dj@>ep{yja1{Rfr4q7Z8xAYP7E=vvj^<{"
    b"idb|QNi&hPyA4mUp`A@H_xaf#FWcv1BOVr5wz2Epq530@G~FaRPeqz`z(CUurZwGHD50&=9iUT2nKUc8)h11sy*>#nNn*~)mQ{Y0"
    b"*bGFqsjYeqSKDWzTWJuv)y_?KkyBFoN?anN;3)I8P5y~11IP=TB?RBR;xY=eo1$((VqTSr%WZTnbjp<V5|{so55n`J6&-DW(@}4v"
    b"7TLLL&rJg-jT{jKtl_XbF0q9EM{;!b{_X4R?8EOb-kl|6vmgF^pS^qg;VgUc=j+#JpU;!@@Q`()<jufWU;h57=dT3*_~#c3Ho?rg"
    b"EE;oc1D|z@8G7u{j>Na^Nc8PUM0O-%I}*;0LL(7@k&M_^iJl}P0}IVTqr5?ok%`#I#K6c_$kZG+c_%3%y&UARy}8e4zCC$!?(<(S"
    b"!;NOWk({?b;|=oNFx%-|$BtU4K{k1dw-m-Ullv6jqSLGv7HM(p2=7P8E!JS)F1jMLr~iJaMG`czXQoxh`J3MSg`4-xTX(4#>2xLD"
    b"i*yDUMLGl97wM?94kH~E*)GyitsR6XEZ2kZgmrpU!QjnyrjvhABkTs?L6LBadYbr7;Vxtg&Wfs5t!x&$!>?LvpjPz&p`+-RfP5{M"
    b"*+OES;g89{C<w$*S?VYj0;tv<@I(ZOo<4qJ&(6Su3U|OgzWEqfhoM?*p<^hTZQXiFu4PX&0O(RZf(&kp9A=+X*D~7AMrVAO4#|Et"
    b"g8qo&?olObzSu6Y1EQPSqbpu7s;@JLxR$&=u~#Oa@Z9JgWFu~P#lYoO(A6&+siAb4a-i79^H;3tFtY9FF2&v-vbSHJJekc0S0)%C"
    b"qB|1=V5f-B&OB{5PV02jc@sjY;oN=evIIk1{}RG%J=wG6gh4yJ({~Np11Do$EIn@M@2-CtqBVaTeP#T?Z-nNHp#J`M$4<lV6hA2W"
    b"NpKU=sL}+$=w^UU08m9!HS%O|Hh_U`vf%5O=VPG=0n6bsZyQPNG(h&W(NK-XAHc`@>XA-$yuTjnt4Eg)`|9V%Iu(Aio!%!%{B>Yo"
    b"J3X>GXshE7tyBG>H9c58pZ;K<9kq6&dZi{W4EBRi?+-KaL!@>lk+@MDQhwCOLUTb!ilqdx`*vv;k=c>!-9Ec@LR_SmcXtyOfo4O{"
    b"6hPyy7<|u%I2cLyTd?nO9F}^E(Y{Z6o?ye|7YK#WhH(g;1&7_Sbe2rDxoj0HDxTNXj+I*}>MORW^7<<cd>Dm_x7|u!T7DRdkJv{*"
    b"Nga3<t2r-O-7uXzncA%vP35ntH?nCP&;u))H3Sr)n)=AQyp|}_G5j?6_Y?fKYHsC_n7*BYTX(r+ASTyePigcko1a)1J@7NCK6g+Y"
    b"aij#}&XYh`Ox3U_GzTv~B)AS50IQ!QjBYw&kc3gWPfT^C5xvE4=1TJdnYxd(@F%V!h%>pJP(WE~PWFos6qQh!RHikhmxDJ3-nTy1"
    b"uhbo|O-I;L)zTAceo)SUd~P;CB_#IWGqk9)Dawj%xZ`%{trmXu|0~`5KTt~p1QY-O00;m803iT6Htnr@0ssJ)2LJ#b0001VWpi|M"
    b"FK=^mV=*!^FK=^mV=*!^Uu|V=Z*qAqXsuLhPunmQ{hnWO2NEPJ8KqDO(GY3Vq-hdJXw#%g3{@t%1&hQ+wgY9rf1e+X<Fpj*<xlqY"
    b"eVlXev3Gaj>)FTe=?N{6NlZVN$P}GX6i4vs>?GZPH%z%mE22<Do40~o)dV;zFp4%QE2^eM$cPZ+ArB0NR3&99G*K><KvIV`?S=CK"
    b"Z+nh+SST*?C@MIU3g@>18l7u@G*vLGh`gR&5{YmO!})MDv}>~7SJI!(ceLJ9kh;sc_o|yucd*Xul5;gBWhqd~7UbCFjC2Q@LcuB4"
    b"Ts**I1bXQn9345%nMrauRk_1H>F#ZV+v^>VBsaUq=ihO>Vf>zXS8dWzrLKt<q{e3K9aSV{>`x0eJJ2vmuNan46M3WK_Qna=7A&~*"
    b"a@>)sL6^L}qce!x*5t?GG`F_eDv<Rq2H_l2I7ot0X3e;O*yFl<P_CrgWpFTo!NBa3UX)o5-_x;29NS9gEsnGg!z8&#Aj=>=gtzvX"
    b"bj+RsEA6&K&<m?i&zlFGrv8Q6Qk+?CDx^^y_-rOo>Clc?0Kg=etb`jLu^sXj#CwflZ7U^)$s4PsbC>sGwXtTYYr*fGBt@e?lp3cf"
    b"1Q+qfH%1v%lvJ8^2_L?^KecMxNLEp-PDlgyb=Qr;j$?T+{SH}Ng$87DXhbzHvC?P^5Z|WZe8XH@-)o$ky`SO2Tw-DN+dtTLzy53V"
    b"+hU7kA@L5jK-CE5I^gb~-4ngzw1j&>6~6R7dv9;)y@oOgb((c@czW^_^R+7dW1<#qNb_%nZBV}`%KxtaKxaBIc0$baKyUgbz-T;P"
    b"4edP+^GB{#rr!+)?k8>st$*oXP)h>@6aWAK2mk;8Apn^o?H|+&007M&0015U004Alb98erZ*y~FF)}hQadlyAX=Zs}V{db5Z7y(m"
    b"m04YK8@UmF=P3|84Q+~&XnT`YEmI{+wBy8<RHD`|To!6L1BzJB-vSs)ESC<DqvQm6&t5Fu4a^@&(Kf4Wfk30X(deJALC*PYnK8SP"
    b">`La>)9D4%GLfN?ELzFvi(%n?s4`<&zFewEg$X+yjz&je8MC(^u8#lt;ev(6NNa|i^IlJ-MXoIi^?ea)BdhPL(5w=*sJ{Mg@~j%?"
    b"rnl62%8Jk;3G>r8@U<c_<)YAeB#o(OHuccTv{<S{_8gliPeHO2i#*hE#mrASibSoYNM%-5s~=(FBG0VO6R(RdGZE!Rr4`9PCbyFT"
    b"yS=`?8?foGZ*Oj|FDBEec=z%A{dB+<rAlIv=CMo$wAVy33$@A}Hxq^0id1P?v3q-dJMHy)Q39r8pFouhv~|!{q<_|9@G({vhK*Se"
    b"aJro3!;mh357^1$tI6o+{(uGi{PU@}egAgKMnAniD*W2(%l?3P)SrNVR<X>P%2;05p{KjJBp%aE7PY5O_iR7U!X&>3>jUY>n|Gda"
    b"vdiEq&t$*fqy4d5G9gr^tPp{b$<iN<j#m~^2mN7ZeV8wd)N45apNQo6U6>fzZ?+)CS{Y?!42GG_yDL$i<XS93EtWb=B~YL)T^hXn"
    b"?sBcD7fpH$SOz4h#U{zaxTUsQ(h~d2nDJPdA_+H~<(efj3)=ei*?8Pc(p|Q=;73ba>a3nhqIduifd}(a>m{pf0?K@m8(3`k&30tY"
    b"+iC*C*~uJ8wJN~Q#)2!F2W3|Q@$0iNi{anKeMQgE`2$<RS@179iix*WZVMZRMIp1;GwYCnaMV>9vT&D0&BoZg7((_4x_c$u_%l1S"
    b"Omi!TMQH<I-*Pd!Pk(Pkkq+2{itTE^R#M%sELe3dHQbXZ)T2zy9v^fJzGG|0zB@Pm3mYB0V%W6TQTG~ZCBs;1^oAlGsw|d|!Giym"
    b"jo!TZE#rOmlH|8$I-4O0S=#KmykxJ~3l_LjvEySl>ce+BYiD1gGU-Il9E&s0$uXb}^R6U33#O^BxOb+`6w=Pgj}$ponBB|ZWI*~N"
    b"4P=a0{ikh*`MM61QVwk{78@%~@M^&LLfykjkrOQ<H%y;T?3b~Z`;4dTW&$`-`x?5}N|CTPfZy!#|4s@)zP%ngp_WUjWfn<+6%S4j"
    b"L)MRMt~UcF9}5`DDxAW|mQYQ>X3h+FLYHr1buXdd!a=JoL(nBPLCa||gjvI#9n;?aFo$pqxL$zCLIc%9%P{S#@8r&qe2%{1D)SIa"
    b"sBn@4w+(D>R^jN)PrN@|$w$9N7IEWV<K3RCx56JVRLe~OD8LL@6atcng?yAzX~RV#$LQw+_5$Km=l2@QI?edgRdZ<9Y6zwYk}zGw"
    b"A$uXtTy-JhytI%BfD}ayYjd>LhUpiW4zT=Z){O6TDe)?lu_FJ{t}PD5;C+07Ks$3B{p2xQ^4yq6RM=-oL{FS<4TpGJ0r+YL#gG54"
    b"BJQ1g0Z7Wn6M~*0rgReoh$Mh32bWfHXjPsauTMv#V*(u_T%Qh+8VnB?5eq9HZ2(@C$11xY^U^Ml{>J-#Z+}7*pf+DBoj$-h`5ALy"
    b";R5l6ifY7$x~+0JITS1lnx{YsNNQMp-KzJDN1(j{qOVW569AQG|CK`_u_Z3?tLr;)`|A~datDU6B`Z3;W}d~obG4WV_#F|((f}w5"
    b"!JU}2EG|7%3#}}*PiIzdw*B5;I~cG8*nlFzu#hIa`#-=zcg%(H07Tol*^~)duYs6D0C2$!&C+-*sC$&6^(t{VhQc3V3c>M_f&U?F"
    b"0tAYEoLKYuwmJ8IWVRlEeeog(dD&X&JcHd=lWV*{0WKlVr_;%uxcqR7mjx19e%XKeJ`sfEov#l7N2C($H~#qqHI8uzW}&gvdfYO^"
    b"^zQQd*Sqf&0gj4pyiCG-Gv0>CO<f}Qm~qlyK*kl-eM73IH9jX_E`S0K?Cxjik_=p^#O!nO)OCld0~p>(gx8_oTvmx7C?F%N$1%@j"
    b"jsbk+Qj>~E*(2u_xWDTb&CP={JNXOKQ48|B8!3w_YhvdTAW!gv#!+d5^U`kV#Q1OkzkpmUPtctp0U)-f>PH!6s?stcof%+#_P_tS"
    b"purZ5Z^QKJ;~Abd3{QP-I=~S6xdRNd{0Ol>GH8aUd(|{yW~fnEflDhxlU2^DJ_HXC)Ij^-N*@{&$^z;=pu7r*Aza9$Pt`ChQ;De|"
    b"Aftig{%+~7bBt%~w(pQ32e5j5KPY}Lk*^=S9DJvMP`%yq1?{Zi!gPiQnGc8^z@8Ivazg()$K4fB6@L&=RgoDtwT1cI)$pBtRzuh1"
    b"Qt%cSaSBv?XPhX7FY@zU4P3BRNTCkO>f|#wF?T&gk_1ljkZ>BH71vxOP-=r_3p6Ak3d6Y3gXX@OXLtmyaR^q>paYr|VvdkII399n"
    b"E9N*d4()DcA=(q+bORzc__j1tNZDoTZ4bG?NYEuV0>q04IJuwT^QWEIZaW!Q2%`ZiL7&e%l(pBs2Bkki_8PE{7ncKeJ-x)b7y*8V"
    b"d)$*c_PS@}-w;4{^SIC@`2p{x;I7^G^_#|ho3v6%><U@qYXiV6OroA(U)z)AmLMIuOHJ59*e#mvj^TUw?j{L}1iTPLT7cdGIXq~<"
    b"*uL#}j_FQ=`we9e2*wSEBsUDZLVf+DWpHvTp=4%PH+KXcjM-)q?1123S%{P*kG}BTv{JQ4wTjzs9QA^G=b#Oh2keF$ue8q%M%gx3"
    b"a4xsEz5>&xI&j;2M0qV-yVqv3|Jpz{z=pMw4{og^+0Ar?bfcaU2ZsHRBo4$BCtJ|e0cZdf31YS`FmgivKBnrM%FvXWvK7t4lm$>C"
    b"Eliv?%7McYRH3I)5rqYSsx2R_^UxdMap9nuf=+~mYZ*Z;Wqub+L;L4{w311(ot0#KkF_}sGquDvcDzSuXM=mG9aoREEpT7s7tgcR"
    b"K~?MzHb{q)JgH^V7#O?Zy6B$dA=kL5?-y8tQA-FEO5Osu30lX@=+}UO0AgXnv`Ffvr*lk~41;QeN<m)%wv1LjB#GxvQp7K`GJ~#T"
    b"Nmboe;-5VuZbaSpF@t$<OQ)v*gByqtVe<s46V{n6EKs>(-2pmRY<j>OXi_-(SA9r)!DIa0`G=3<`c{0ny14#y^Ko)FL6qn&8r=%^"
    b"(hldN@-dQyWx@4yqIIqZ>@xxhKfWz9i~|4dUvlF|?S7>m(i&lV;MsV1bq<NkbO>yyfW#fQ`|8+)0(%Ks<{syF{1~CfpZ|^^fn!WS"
    b"_o~AJMfi|dmRW>Qjh=ZhMN;;5Z%Q?2!l#`&D-$Ay352^uyalGb>U4+rtVRdwwa?Z7MB#akTY7Xzmn9^iFhZldTSwPy>5Kx~&jYA8"
    b"e^A-05qHkDlcB0}e7j|A?{C~{R{7MNWRY7rQ?{}~qjB{};wmU50ZI{ZnHDB+><83gWOh8l=TiP#w(o6#MBu~h2CEnL#QV#5p#i}i"
    b"lu@(7&5bSFK1lCnr|rkHlR7oGZZFT04OWHcZ;N7V)a&&W{=kATT?n$9fRv&#A-I20!(ZaGOT;uDp6h#Pr80X%D?uy`_;7(@$3nz;"
    b"Bt*Zpa~Q@@s{NLLSDh{x(ryYl_78LT``wvqesPFTS0+!^67l&;CdHWFs4Rn`MNd;}e3Nny6JTwAK%7INKP>EBp5U7|JrFE%_;2_3"
    b"OZV<{NOt|8_`~9_<U{o|hptXd2W!|Jka={}IKdG*0mu%?jm8iixdunqrR0^MTjxTij4<(00%?V?X9bh)*WAN`DYqT@+{W?eFYw9n"
    b"$e$gL3w2%Ea2@J#z$cgQCsWMlpU$s7yqiq#s`maF?pQN<hnG9Sb>Wq*@&LR0bUF2v@M8M;u+C6)zmw_bo4=l%jM(k_x6D_*ZSL-8"
    b"HxfgCP>>1gkPaLXVFrxM>MP)ey0H4WXCRhmPD#8n32miwfW!Pz;;+QpH{oA;0f|XA-2l8!Cy&Yo)ib-33C90FP)h>@6aWAK2mk;8"
    b"Apq~rx*_Kp004YV000^Q004Alb98erZ*y~FF)}hQa&>NBV{db5Z7y(mtz7GN+eVW9uczoi&Lp5kQY0lywkFJ3N0uG!%92--otdL("
    b"aX_F+!U6#<F1n0X@3KEP&yg3~ud2I&1}~C*GCYYzG`g#+tLxs?bR6fbOhjI!!L>L&KR*!t?qDE}M)FShNhofjP^RMS;#d^vL>5z-"
    b"i82ZCZ<<K)S!Pk}7ilK)U@F5hmRZ+voQ;iWHczuc_}OIcXSv)MXX#7?X&lR-h|(k%y2C+QCWXvQ{~*6HU#EUPjiZqo8KF;+rg1fH"
    b"lBMN*bZ<I;$<xGqPjfY9?iU2WjQEI0(<PJDw=$VmP%xpqs~*bHJWB(a=T*yn^|g?*`8bO8x{7Ef%`~$#NsBazf(`W!6L=A5>5bB~"
    b"@BndCbv-*hy=Vg$KlBJzE(=4Z8Hgq^!p}m}Ig~*fO3w%RZlrgcW}zOM$+6625=bwO5{*zE_*vo2qO6+h=Qn5PZSl+D(feO8=f|VJ"
    b"A0B%j(emrj+lyb?B2UW<5Hdff&Di+m@a#|wnPjfV$a!9?o5?(lZ=~Dm5_(CoasKJ&k7uU`hv(<syW=<S&oQK?TKC}W@Xf`ccXI0e"
    b"dUW#k^j8s$u{Yhs2eF1j;UtA4WSmRU+W=*|v|ZgO$+6LH4;U4hOK9l1#FlWF6TJxhGRgcxV(CTfv|2TtnTPveUcKmfCYg}vhhg)w"
    b"$lKxu96OHG;Ej#*1MlbK)1QI3GY)-!Z*MmYc6+1UZ5fQlyS?qbasTD+U~hYSCk*z+<GokAyUxbx`P*vLZtvx*y}dnj-rWgy`Y&H^"
    b"2fe+WemEG(K_LB|SN>qnAH06;Y`i-?xu}Nq!_eOz?DY4>JFj+M@4g<t@?X6kh2da#x8K_d$G~HEdv7mvHqH*uKOJ9q?~V?S-x7gc"
    b"CnHYr#<B>ePFpy^y!3+m0Q^Hwibk27M6{FMZ3fBV7a$S{mxLgaUzE8=yn`1TV)5e;8+oI0JZ_BFj0bx95aQUIM|apfdQ&xJlaWVK"
    b"yAtZc{3}ozP}}qdJEgy*Wl?_{tb_{2@q!|Ysb37{rJmSlZyv<g-W*$<hTc4{-WE4=FZ2t4;q3~*)HC;IbC8vKvTQLKZu+Ze&}dH5"
    b"<exH2tJf>Q-=e1{V}G856G4sE#>Pe{$IP9qPdzAs8Pu=a+UMajtaO0whXBdsCIaQUP{yuva(GHQ+xu|-kMn^?8U?UuzzSg_ZO(A^"
    b"D~vKIB_rtks#U$hs$;z39uU4V&$dQUvPI2Zc_*E!V}-NbJIIRN9Uf4<u15ejC`q278|AED+?D_UYOVU$ul5@h%=`#S;~n0dq{Tbf"
    b"kMJ<d(##z@9|>iE`E+o0vAbg#rzjV*D9@v0qHWg$A^PaltIcFlW{J2YwL^Hd+7=={cp%NAJGXVk1A;UeN0Ty>;ffvke0X+r{O02H"
    b"jK#59yqd~PQ$x5SYB2rlww6T|){tzNy7@eg3cH)dG_2A_aXNBIkG6%po5RwgkD?thJ#b|m%T{A_54m<LR?)_`n@{~d2uXm%Lo5@Q"
    b"2DTo5>p55?86aS^$<SKesk{rLiOdVM{bg9qXfYRW)Mq~~rP-lRiRq>t4rO@617k+q`q-otO{JG<wD}lX!&T$jFpGH+B|iBSdZ`%<"
    b"WftaGZIdo$M5TvYil8Lfh7yzbem<q4mujQO;2l2<p>bh3sH2DyA(L_@$pE=}s>}UO|H@)gO>8D{my8oA<<jWO{{B^08FJV0^B{`I"
    b"d|6VVdhPeGh@c~9-yv?Uwt*V^+tfslmp$(Fs(Rk$=iZXGA^uMaMnrErckl0SUx7nM(ZpfMdY#lgFK2qjzly=j-IelZZL4#X-1u=6"
    b"3i3)i8V+`tok<u=K|5y2nxb;opU<KE6*4<SLgFa5Rq-UPTXkjpfC%AcXioi0K*$vLfml8D>A!pDJi&uD3pNm>`6k6w<7x3#myMuT"
    b"$U8{)Z;8|Wl14RVn}XUPa3mg3FhjGkhHJrub2!a@4Bw6XB6n1Rnb=~tYv!Vj@nqtUs5PAve_?7UA;Mg5fL5D*@#E0$PmleVM4M_H"
    b"_XDfC4r`%boz_znG28bBe=xSl{3M6**OW-dWB427dDwG)FFMv^t2>GcPZ1FN(Gh(fnn(YXqJb;-3&`iMbr1J42>07!&=xyv4fM=^"
    b"RXxyPBY-`3U6A5Oe#>*V=t&KFMhWHM95{%wS~Ecw3UV%bcMsM~`*)ARFQ`#()_(8RozYU*%Px8U8U78fNptYVDwFN!*F-i((tRaf"
    b"C`@bekcqB#jEwZJ7UL3RW<1vj=B8d-o8h#D%e*0e`bhy-F9H60o_Wc%^=!3DOvr{{4fG01g}Vl?xjHJ~sBU{f3>{v1o6Opk7S?UF"
    b"|ClS7M)UmAIl7>6&Q-U1uMBFTd=1mcmXxA^-rdXBS|j*3(Q=nQcL{VCQmp86g2>bmm?6Xb6Ms>AO<>*G<sKm7F0FaH8uL8>_j}6x"
    b"(m;AaC;%2e@(XI9j$@m)4~`-W40VyEv9r$r*-4Dp`(!Qby~GQ&G`&NIeMV4pE{llx0-YXu`vU9i?~`O~?~9#BUOVC6der*?4;rlM"
    b"-9|~6-nt<IzW`3heH$@*;m3JXfvC3qMFy$Jb{iE_Q3I(%FQ0{_iy+-;b-}uco5))-Swjal#Lp>clm4uRtilJPGAxjrrMH(3NeemM"
    b"S1q=#Xd}4?$nM)HD9*r=Q0WRzYsr-H5*SP+IL;M|4$q`q+}_<_(CY=H7OPn`mpia{eQflPs?&B*PXP*Mq~&J*ovY9$=VI)aaWU+X"
    b"njb(2I9kSE6-VQX38a;}E7CcwRnhm-j?Au<etIFc_YhPzTtS|=&4bw&REYejpjGT=_BooBF}WV_z=N_-=3<Q4X3G9zTc`+LKd_~-"
    b"m_Z@a7BjF8`7<}hvV14bPu~j_hKZ5HCQov(i72L0!1FCSZ{8jVkfcB#!hql^P6Ea8AJ}4|0g-)9uzw}zd7w5J$i?T6d%fPEE8cwW"
    b"i!ujKV8Q|IJiS$}V3+}+tXt_-tupjbTW4IdX6Wx=>+!cYAhOL^oQE8WRe1%4(#4TDKR!Gk^mY%#1sjh(<mof#wSET2+(sc7{y>SV"
    b";P6`6U4;vUf|z<ildV9j(OcoTJ!Tx$8?vjuPJaze=F2tiZVpbfl^3&~-LOI|H9L@#f*mkI>D)H_k+K+fUMcxRr&>4_3$g8i8|YIy"
    b"f!!|bLQ~5*)KtCe&i%l=C=+@J>&T8BsiCO3Q>Sn8OZc=vIL$-$-@7w8t4HaKQ8Rt?k=McjSq-kG5<@k|>xPOd`dM*$OSAe4J+l0v"
    b"VV3l?+BJb7V$NnF(=^Wm&n#j1zzeBk!$)YBubGJ)$>Bv-N<tM|G_)6e^zo3J)3R9EF0*WiUHqzv0w_^JAJm%U!^LD>t@?`WzUkqU"
    b"Vm8r^!9d}(zcla6&#q<G7BBpaMTExbNOf6%lbmvYmQ<D6a+YDzrxJ(|X2JbuG<O@BFzl>9C#%w?9CNO=9X*+_tyPvo5cg}BijZ9H"
    b"BjYB1$48$Jl}Rx&vFt@O=&gMEOwLl+ck-_8*`U~Xt{$jzJxo0kur!VvQGyMzP0Lsf#@eb#M=kJnA2jqwgehM$ZVc@{U9oqI)OmOI"
    b"=EFCUht+IbOl35gf*dK7eeB=sEZNr)ipew1{F!u{ig2FEn@HYv=kuA<YGgRtPtW`HlyrLkVgi2naCEwc`7Jg4G)*g_$h%<bClk41"
    b"UivJCn>sdWko<Cg`)c**#ds7Wc>pC4$i?D^oi&4(w2S?LqZ^Zud}WkOXs-y5SAqvc<h&4W9s0G!8B8wxPkv&9h)(N~GZuL49DMww"
    b"a1jsu=do=9$A=1;$Hfp4o;$!lI_o#C(no40l}cE>8u~QZ3_(V|ZoBC-f)re@*^$~2xrBmPzXbTLn?oI~E`Gv@f`W`4UhVT#VOt+!"
    b"*W=g`k^KLx=rB+n5O(c+lP+U^c@z(3atMm~`V$ZxywaZEpI3JI8i{)*si_<?N?!0m1b9FhL>Q+zxd`=C;|OkZydWD*YrArfpXUPY"
    b"#}BKnw?3>fF+O<}{az!%s_blA4{9r>Z!4>tbB@Hd`K61Em_e<!OeSFFUrR3?eZl&3S1r0q0q_Lyrriu$8=)!I>t-XToFfXB0&x!5"
    b"LHyue{?`w`Wxpj?o4<9_)(`MqH5fAmorls9B>8f&tIZjDjlQrkY>O}H2$*BF6XINx@`e#$CuUfm$#V93u+!7|nQMA^>ChKSlXVUp"
    b"hHCkA)H<ejpUL;@4+e<pvB%xnwR5GTi~o>vF5aJf5+4BOhn%Df{xMvrnP2F*T=+qT@nVWl3K$1Id{Y%$$m9knJiK^OpCVwg;{)%_"
    b"@i9Vw=fHWaeSgvy&p7yoR1HU;XsFVrtf?2$xz-RZXRhUV#t3Z&!Hg-XMz1}_RfiOu9OaI!l?u(C&Pbmf2=ErV15n}pAHOGm{I1hu"
    b"VM(t1AO8np9&Bz3L>2Y%PU9Gdm#KNgitg(bWo1(HP%xFjb?uCkd{_up9=A38{NnBDr;D}zw~;b1S^HTBe0km5SocwKgNVte!}}0{"
    b"GRanv^Q!;&Uqe27&GXn#nxPXd@$v<+HSupJ%<emAVixZ(dr}@`O_1?SV6m1U#L7eb->yhNnUr3;mcx!Mhpp!(`r6<{s~&b{EKNj2"
    b"(OQ%_mY<bI3UsDGC-+D{)!;^D6q6%flkbaT6ih`u{;HHzC%;dEp;Bd9C0KmO(Ck19qdk*pvL&IAP>l`S5am-oUTmUgGYZ@ihM)w5"
    b"_`~gO@u8h2LhDg8Pm6<hLn#%yFN|GvO5Ix;MUJS&wkji0t0m}m)<V3_MSx48Jrm~}#jfJA=i=XI*oUyxpcm93<KE4symqbaYAy6x"
    b";nLntfxaMBvf6Q2vdSFht#(pW8W7!|@SNEXvCD0!_#phKo|J21Z2AHl+8?rWItQdyzQBq0M{#`BlaCKp_xw&!B3GmdoO{~XSi;`("
    b"L8~Sc*-DCT@*;|3P7~AFJmmt3o1UhLNlvY&O@*lXa=EYmb~AE9+z}fk7^nW#S_l>wR216e6UoXqSv4$?w`9)QHc}FWztFMPDlbWV"
    b"Z-k4Egp9~P#n^O0j3EekVSvZEK1rrYT2{%x<2v#IyC;GjJ%3kuXO!7rA6xJVo<3ZltOe*|#=~W@RnS@xbk0Ih#E%Nhdd%qajNW@-"
    b"P>)*=460UpZ9T^e(eL%d)|Q%TJyPr4{y&Wf5LiEN1M&{c%bP5iMmPRM3V6tW{2nR}BzGW=WRkCmZ5kr-eB$7#2=R%SePvWJgV)#V"
    b"_FuNe(`J8-;OJo8QfC(m@ZsGYj!?KB8&3V#?mePFGxO6Mxuidv6B_FTKdvRXz_7~0o6pJsPNUS+@lR_k)Au@J&8uP_o?b^h<y@VI"
    b"X+^Gso)>k*Gi1A5o$;CG)m%{VS)alhIM~rR3KR=VDw+J_cPeD7_)V3~<WvA`Dszh1F0R32g`w*3-}yb|Zsw&fy5wWqy2y2*x2k7C"
    b"AJa_vylB3a2cCLWfAflT-py}RMuqb5x_W47EWMk^gwh&m)_huo!KXUp^KDrWIlAE<%^D(wMqB8z(N=|sK1^=*uHm(XsTnoZB|&V6"
    b"OtmZ8U|nwa_j^}D9kY6>Mw1SV+m6{<GgnvDP*`wOb<npKzUVBL1xIi4cj7-w_&rc1l#iQZ6A@%Yu;ft?6>$6zocMVjO%gzZf%D^A"
    b"|2`N0=Duikt-8BJ$`B*Pjh{t)8e|BjYid-EwptWrcVKtzWwmSSWODKZg|uR66p2|IT2~QMO=2+hGY>*d6-Q3HVu0rHlwnVkn_p3z"
    b"$vr4IAV<B(T+)J2->}Yn_N(e#sB)!mDiqisr31Il>9*+1eCYWhl^NYYQNI0r>|GpvIP?xqPc9Dse&Ohycz<wUN*epSBEUw-88!ib"
    b"%S6{?Q#oC@zfWl<_)*mfESG+fWg7Il8rTJVEGp(_)uN7K6B%(?Klc-3IL>88&8Zb*Q(_~UDc~74gnT)3R7;x5tjoQ0ItT1yJ7gdq"
    b")Pf&H2lx#qNx8Y%-xHm2l6K-Eb*@$<6ISU+4nEdF9s|<QF9D9?vg5a=k7K>LYHVg#-cj8#;o1oT70yvfYn!)){%k@AV~LyZ4^Ixy"
    b"jt;!DHy>6-NcdnVLd!`BTTKJ|uX?@Cpx57HDAf}t+`L&20XnIJ4Jl)W(MUBZ>^_81hHq}osiQAW%T83S0c}UGzk=#x2ur*Mkr&oh"
    b"u7h{vzz=pw!xI)%SdXP;eiIkd53ip^@rBF9uT=kO!(jKB8o4^8G9`Zk$ns?X7hg?q)M{%(^en=pz3jE}Ed`@Ipf}R&zRLwN&jDI}"
    b"y#Y9F#q*grE8{}h|33q*d0Ar1j|<9IWd4i`+DGNs8_B7E6Q$WV%tGL&VeCN*#NITVMO(!z%so1QN>-q2Q^?Mte%pl2vB7-a7_8-+"
    b"f}^2m2+1m^Xt5AXDFt1R3Ta~imXH0XvafoIug$TV)aBQtSxw)s&$Qa_|K&N+M)LD1=lg4Nd(BYnTaN&gWrBmA(dnX!ncc-CKB@e*"
    b"WM1f8->M*wT0vfQL1F#ngxV`o{0UscGJxeyQtQ~rFT{g_zEB9S8g+EQmz@HMmMCqOf<@Wv7CPXGvag%mGnJlna%{&ABXISUymh)1"
    b"M@-?7@}z1!mu{AjNbx1SEmI4VMR{=J@v!dv{?<5Q(AOk})O_j0DO~@Gmh;lNat)RhP0`$qW-y^pSmRXPqo`|}Jjx?IUBY}I#m`44"
    b"@MA?iOq|G+9bNQ=i4Le-QwAcIf~qOX3}EI^l3hb*uKj5Xk9;}%I-FZktW}@Im<xd23rTm)ur+TD!ChFIadbCy*vfPq-iu+iA6iGN"
    b"L@5T>%i^jga~p?VwTR+lpNDz;whK0JngbfHG!c@D)cB2cEK=7sEx|Wyos9A(bZby!4%Kd-xvV@vTqt*2U%A*UT6`|CyH=;Dl|NVS"
    b"$lz6hCWob5WCXc;P+2p&q{(S_LrA{0nL}YoNF4s*USNfC?u98IE}}=QOFk9jRyWsrEv}APemCHkrmVT|QMoYBx&+I*-`1mq;a~~k"
    b"^1V9lNX5&&<+~v2vj}75jlUJxuen1g)@HUA0X%t4t|Cd2dgP^0G*MM`!gZxKRc}-mF|VQ0B08%EJ+)}(<W!vh<K)26-Y2s{9E4qc"
    b"S?IE_9gh5dHcI0v!_mBp+bmIHAF0_vRZ=VMGa1o(`R2{iO<$M((WUq=BIVXbZN6^PypRMnC-Y{CjcfU+nR;q;yIeMto4Ynp^nB+D"
    b"b~UCd8A77Z13emq*DW=tevbxf*H^Gzpsw%5jX*nw#2xJ+s>D_S%Sq#_hM$Jwl{rU01_3F)#2~1SD5meD*blB%#LE#IRU4_QWUAuI"
    b"=>=8ario50WbjNV`{MJx0|+UMGb44`p`<ijf^O|!wTPqWyK*#iQp8gzRrTA;!u-=uqCX)1+UdQ1sj>||UvwH)hdXqtNDQP3dQ259"
    b"wP?*kUoG`Pk8ZVHi#1<Fi%J4uilHPEx)N3mu#^Ya;bDz>i+PO;OQS9g67h{omNkZ`%^O`!<%24l4vQC7E1~B!P1Sj!=v~*llk;W3"
    b"z7Ty6nu-2rAJ??kmF^5x@&)dpc&OIu5G9;_t;`+cLwNbrAH3Y9TNVu`;?jXXZ(d&616ZX)m|34=oZ6Y%@Hn)o#d^3FOsZ?TA^K?t"
    b"L1&wcO53-btr~p8xu~bHu3)0USlPxcOH=0l7h54#gtMl=>NMgDimP4KjHekQ_ozTOW49e<S~O?_?x-zAgZg5@x61WwGf!QuM}03E"
    b"=tmgOjLLUj4A0smN26v%bkW}kS^HiKT^red_Nt2oRo_yoZo_l*01#_#FKK$&5EhiS*2!AN)WvY<R)DlcZ~b_>Ax|0*11>Me&UX*2"
    b"9`}2@e}8nelDt~0Hm}yh<<eG<2eD*>Q$3b+Ok_*EO&hv=pw>g^FKC{cPbA4nkV1#@a#>te1BS8i+kBzQa6K;3%{5$Au$!+cYSq<x"
    b"Yaw{#Yg5I&0cDDJzXc@kI(#?;?^IGn$xr@qlTG#0CVvx}LFtl;m`6$eHvpT_;f`Pq!L#vM%*padVv{6g(6{uBHfuiq*$$7dR1*0x"
    b"=R5GF<X=k2i73iys1eHTY<dbRI;Ed9aa#7}Q)=mk<!lZgob@AB--d`KhJ#i2P<3L$4kFdCI*7E6mi}DiSVuRrYkYV0tq+|=fTE$F"
    b"X1E?QA-*w+(y?ZTsnS6Z*>P6HPIXja5<p9bXLZ<Pt&vXzsJpsAV+A$Z0R0O??fS;+y{YhAcSJ{3)z)@DT*H*GVz>rWRtSursm3Ir"
    b"*K8KnY34_ZS19f(^QpQjVY3Gp{3ytmidnCeI1Ruuc;$JNC-FS?M?7!lL(O=)gq?rpCsUQ-{Jr}oo4_wkijVvTZY{#7Xin%1J$OHX"
    b"=e4YnT|W#xUk`B|vu)t$;(jiNAAMEBAJ2!*;T=|`&aiIyw~9DpMbu=bf}tZ%i)B17M=Gywj?7n1X0~$GWT)eC6hzPkJXOapL(Vi{"
    b"EB^iH;3=RLSFD11B5y4oWFI}9<SJgG(vv6A?R2W&dtty_!LQ&RaFP0`4B@nO#anfMQEcz1tMSA*e9@~d$|R0v5z&b+cRe{9J6@C*"
    b"Oe0`6bSqa>8F>0*ypdLYX_8+(372PX3&o;C*m~$xaBWGAYB@*RNNH_RT@{>^bQckDN<MrP7uQ1h15ZzQlXsLnHYjJ-mGS)vzT#;u"
    b"qrW~QF_VRV<7Y#MZ-JgySbsh@SJyKctFt{sEx(*oa*x+=pWsgs1(n6oXzMFf8hidj_*=izK~G(^`wgRK0^Gjxtm*En-IabJK)s>="
    b"Ek&bdk}8R2_)5&moNOHaD{kQ<(^vvZll1kkEc7Z$7yN@6Jev{P`j?{A&62JWu%#EZ-KgF)mP#yQCCI1_gPJ_G_3BriV!up+X<e15"
    b"vV-UM&;qkVxVWzB;6jtP#S2Eb-JlMnucup--sZ1$*3Sew3t-89t^v2bV`%*}-2VqqO9KQH000080000X05S!qDEJ2e0A&#X03-ka"
    b"0CZ(@baO9nb8}-cGBPi6b#7m2Vr6(=VsCGBUvP47Vr4FHd7W76bK*D>|IS~b(|s6w2OOI`fb8)hn~)jyHX$3BnYzp6T(T^KHh!%o"
    b"ld!4z->+MK07+)1>Zl6XQmfzn>sBbG=UI}oLJ++YB#R=+C5y>45KrWG@f%@jXm+keHk;4SiA=R9@<PBjVVXp;P?~(0Urq_*TqxyG"
    b"N;@5y<XNE!E0(}oiB42x3CWpW#WEoE<_)|ygqdod3ei55X})P*)G8KF?MoTtMTXLv6)loHlCkJ?K2B~YWNesQzK?6ZZ##uhS-cjO"
    b"?Vzct?%d913m`-4dP&`R_nrCd)9v}hKc8J)O&4<@c<vDRP=}rpDu%8bxufGyh?CLr5jz}4C&&H34MKMaE8ekSf#<r6cB?}&Kak)?"
    b"|4+41cz!VAZpa3%=bf-a=DB<T-$#7p0T(g!7!MC4K4PP{&YLG>!lR?3J`V<ia5NeY-Eb(}eiRPGP#hl(25dAOje?;U9>2+?kczK+"
    b"VX#C_UW5j)6Yu1ZbLI|5$A?k>WZ-#G0IULUbmFnW(IKkywbSW@B7)$s(D+mdZI!vwu#niNMiPf-Ewj{*VzyM^x^0x4^V`YUV&Y%V"
    b"{4dk%i`f?<BM7;ZvP6*an9x*HB4Q<oYgk2DVUndw#8WP~7NO6xB#|1jkL-uYkq~-i)jCv%;}CLlOd9>jfnnAX)U5Ut<SW4+{H)Y@"
    b"sjWM@l$v%4?VZCnFtIA0HY^ol-7_hT`yVG~7xcc{a{l2*izhu^6s734?lRsQ?>o<SK&Z?uyX73pDB9N;s^hzg;t8|WOS2w`?QIwS"
    b"ETzz`{$}aNRu~VBFBwGX2g<jMAjq|^|2BRVNeD4&1eK}FBIQ{qPWLn@n1p=z%;Hi^iXsEk=%=({Qo)nT%7P29n`wbq^jum0l~yWX"
    b"#_y-Wenobghyamgh>-%fSC5Y7F-6#bd`FTx6l#+K7AlE+aoJIMEVV^h*p>xRGV#}<ka4yI-+K0)dtaS3+TzJVIFU?47ROdW|GRV6"
    b"{F497-;?>j=8MUd|9Nsd{cZMv+?*{w5(_qLjB}$z7dc&3nt`ulky^D7oBV?ux#;71;jZW1V-za;5W|;+iJ7C;bnEz6PJiX|-_cK7"
    b"HyDLM^V;QqC%>1h(4`_Z;3_CR{=k;-z)GDZAd`dL8;5*G7cmVgrb2{@go4Mc(n;040s%lEuwBF=0faW2B+0@Oyai1OLf*jtN+iy%"
    b"mmLMm)`QrLW0nLVBM3F8B+ayWazq-cM+q&0`uW2WonSW>ETGwiA}E(6VG6n&XbwuOL>vP8Fs|iVAPnghm=DDm2#0)9Rri!3bfAih"
    b"0)1sFVkFID#<8^;nl*?9qc6@cr<XI+UD2=a6v-Y_vJ@$}g%i%8+{o?OmGdHX?y$&Bi^E(6alTO%5+}-x6_^MutQI=<AxjH(fcyTs"
    b"k0dYa+~6*<txEt;+XjLSAJD%RU!`$Xuco-V%}(7Ncr{40jiHOvLGlPoT>{lmWAxrhQw?wQlx@SV!V-v-uaFpL0>nNaA>Bf?O(zF$"
    b"=q!uXK`OFLDejw2=bK|rzIklI%kvVrnB_YfXCN7=y?)<^9eQsy3fI(#d3grq0*8RW2reP8u?2nJcU`wjEcXe1;nh3o+HEavPu@|)"
    b"r&7_X{(gZ@_|Kc!^m_5C>~4{B(xTnXMz0{<MY@DMf&gWC4n<hk1ZI*My0(H&$@7lXcR`%-2Y_4frpnTH_YEo*Eb*26OKjb6`33EV"
    b"Wb^0Ke@|!?=C<mAY@>y;(EOl;zQdBc(}u~tP2RuQe@G#bcPR`zthIJXa~1;2mKB=|S%8$R*jO-8M)GM)>-hB$r+T1Q4^o;zu_w97"
    b"At%cL<>(W@punaf)8&|!I_eE8I_ThAw<->JV$#M;gTQ0ko1j%G+-Ybafy|N<$dv9=IgbSl8UDVRX2;%}DX^BILVq%&YTX%N$PwvU"
    b"767zMNN;KY{cJJ2#kRX{AP}<CbYae`ZY-We^$?UY4(Xe%nZAdTgUopUVR8*j&oO}CpzQsD-1>&)7nlYjrdeDGfUN3OfQs)go5Q#G"
    b"^{zr$)Dy>!1GC@{Y7CiDNQ)gv*#Z&lzs2&W8V)L!Exw^TL6&L1!daf@)V|+_cYheFL(r`!m1@dTI)s!M!=HH;MKRtvHeX!KJ}tTg"
    b"%MQuBp=<9HW#WfrlJ6%;0L%M1@^U77?UaMhuN-UF<C@8$>ba3;e|r@B|1CS*F${WG2{*iPYhg9!RQbI(z15UE)7$=xh65braJt02"
    b"m!@Y(Kt$FhfsKtrq-7$&VqyIS(`?0UJJZ{ySutcE-0$&yWA<zBqX(o0#$O=eNg`E(o(Ay4@uyYD{#wD(&-Dcr?zPZf6nSnb?oNj-"
    b"CgLZDMUAj~HlM$74Q|AOAXO&cM!T<Ix72VH-oi>pqX;o-{!CuB--tdVFBmj(^|digrjQUNH?t7Y+3qFVV39++X7a-5+t7T$jlPfF"
    b"+V@T0_x*&))c5NaW9}<>BWkYW&RMZ6aiY30J60$lVP%f;#=akB9InheCmkG7S$)K!O^*g8^d=YM8*@{G0Vy9-^Dlz6=k)u{bdIQ)"
    b"3bh^D%b=d%=yzl^efUioO>m5y9xK7m(`y`df1RFxk7+fLzv6c-9<j9;kJiWG42~u>7xROBn(}A{9b9s@(~f!Fjy&cS=bq0008mQ<"
    b"1QY-O00;m803iURNd{F`1pokU3jhEc0001VWpi|MFK=^mV=*!^FLPsIa&%v9X>w&QaCv=JZExE+4E~;9L1?&x-8x>HzMxk$2XtMx"
    b"78rWPQuH=#g`n6<qRqApNqJkZ|NThWj^pBb1`<mm^^m6ckYbEotxIhjxVeN>I%#rMDC<-LpFh4EL!vWnU?Pl#g_S8xHeU0u@%R!B"
    b";^7c39u8n4i)0=%#(F)Kdo*EYCGL^UJh97WI2U%FsYx^aVRg})8l6Ka90{Nn+~Ks>`}^ko{dEM_S2rK8?<2Uo`EvD%-;H4eho?so"
    b"3{UXy;N+Me5B}&~T;AV2T=6dv)T6K4Q4LeiDm276K0ydXI2;aeFg)sAj~ms8G5>UPdqtLprxBd?-d%jANibM{@J|HQXfUABV9>15"
    b"s9K|Uqc<2ddd=FvKVh%eOXU=-UYJC3BP<?4u(VuHr&hY~tOxk0DHPhl0M19SmBBf9Un>=Qj8Im>gUA;0${1||_ArK8IbT=@Q{`Z#"
    b"+*}o)3kjJjBn$m^EAldv7C&&ZaZ(r~HbEs3iBn5S0><JWS`~qrO=71xDcayL0ya@I7Q!9`yU~WXZy}RKKyeF0m|_~?MnKbk#bc8L"
    b"wMj%mgyslC*l!H)?}&p6xxdwGhh7p^u#-#_KRdXU)C<Xx4Y^@NF_S@+3t<~XpYaq3?;J+HNhS*Z27|tx@4v_=nPK$3?JXD?Terq4"
    b"H(Fct%*oao{v1J*d>!$U#KETd1~j_Hk8TqLeruw#SF<D}tZn+%`#P9!;8G*Wta1|Urbs|puoBPQA;Z&!QN;|F(qIt~nOBJ69!c+3"
    b"8dNGp_5#dG<htLh7p`15i}aUZq!Spy6r6_C&`DC^K&!5Q@%|EWoysikAk{e-%e9k58dL}I?Qm~>hQIy8$M8S3MOl(|Kyf5?gzyj0"
    b"<op~C{CMfd!#X$6t%WJ-)TlASs7|(;jMA4xo+~4R6#o*Z%_f4EtlWy?{3nhBjDjqj9o?ISj1UCNDAzwn9|Yz_hh<Sqs@Hh$)m!86"
    b"78tq1iF;+4voKy6JieNQZN9O)lkdgTE+?MhsgtJ9-;3e#@%MtoShevGf*r2ybu-$-R<2Ohc*P$ZV|7P|G@e7iRxE--u82G%hGTC8"
    b"6KceSO_ahqA#9x|Ef4&+7z_s@RUc-8N+<F(tlE-5%Oi%Khc7nPTl6Xjm{YmrrA5ok@Wm;;XZ3qhzY|Jnjxev{*dS0;zm6~>P0NXz"
    b")BC0#cgFh%o!PK6JA8!SF$+6++j*!ysJ1>}i=dL(rsYxiS|-HQIJarwkTU_T#OWe0ZSb@;$yCbDfE7|}Ym+{mSD)H>e|bQ$&_>Nv"
    b"K^hnoBq(y8mMaf<DUH%8h4ZY9Lkn$WDTV83bxTnve9UPlGG2ci?c%-x)th#3X}MCE8j+Jm)Bo9)A-q&;EVwA!E|FMSH9^N$Ds^*|"
    b"b=rSxpi!GkHJiIuZ)>LFBe!!gJU&5reQAlSh3x^wbGc5{Oj;L&JMg}8acxqBz<}faZ&UW>X-SRwY;f}BnfZhF^QIv_?(DY-a*595"
    b"R-0U8>K9f~yp4e<QpofS?`D_dueX;TL;x0PHL2<^RZdf2(e`(@B^GO4R~S~oKSyXU#VR!#677jhyA)lxY5$bbodo+H=LH6zb1JKh"
    b"^Bk)==d2>FzuXaFn~Pq2VP=aQf$zK|NTp4TDxK2Bi1Sn@oQFF*W09s@)LR0!&2IF@ZAv+!%U=X@nUy1UD_3>FXe%!JAFzIZY5P@1"
    b"G;pfG<VfaPCDM*|TXBSU-l<q*ZgdbqjvZ?$u*CSB9oIGxm|Adc%D>2%t*=MBy@HnGordA(J2m}ZP)h>@6aWAK2mk;8ApqvPjVEsg"
    b"005K~001KZ004Alb98erZ*y~FF)}hQbY*jNUt@1=aA9&~Ut(`za%3)Wd9_$ebK5o$zUx<DaH0~L6%|X9$&62KdhVoYFSZ5)5s-wK"
    b"uK=JWO~(Jdy8vIJ9+s0<wjKnqi*I*7?k-3v{cE4wjkGEuE48zgmWHefO<;^9yu<;L6j{kNw}lRgk?yA?D_vw{S#T|gd{#o{iHs<v"
    b"qmjzWLR*rU=jP{zn@y^g&E+>!<Rd3ua*GqBp7;|k{e+cSxl*ZYX1+@N=6e6T(lP-c`$k!nD{G~(BQNNoO6GwzQ2b!n&YFF;EK-)L"
    b"yf<i{%X&n}q!5zv#Hwe>wuKg>(MZS@DXY{-ri-l!j9TYB4M{1rDnv-OO4to5t8yC>FFO7-BJe_Ys$9q&d=ky`wG7;{dKzEGa=>|4"
    b"FMC&OZKwB2rh)`+6@;MPy58jED)PQT)U1xlO)KH8*=l7atAiY1EJA{|)ws6GZd`<-qLg_+w=^WV+@g!_C>;}S0JfGq>&$Q(HP`{c"
    b"kNid8*Ng{i>e*r&1k|cbveJNh>cQf#R6fg;j?c<L1R%6h1P(Epl%(7ka_`N#cR^Law68!86Erl5@baFUCN}5?BkkX1U}U=LMMN}2"
    b"18a`i7j(E#F5*Jmr;_JY8MJ~?;ztHcbx~lXk?Xy+InU%^p{MX&PwF>9-CzXnrR`$iZ&u{6@ZnvLpA_l5L8r!($s{Bn;T^~DF&T%g"
    b"X!kl2eMZsg#L31p{G6feqQj^%47A_;{a|y<5osz@kHCq~;XOSM-~^0T$pMymi{-6qglw>Um^EPHzD2Fqo#c7zY$nWGEj#aQRQ6^I"
    b"FRMFk=}&0W>!o3d+2_f%M0yP#P)l&jlk~}HbcWuZ3PdI?$CVI<AJi0;P9*(A=mx^Gg>;QMqD+=dL-8@H$Z;-?KH_i&$r~^Eb4)Kl"
    b"q&)dvfvg2-rUXiurWW4RweSXV_f1#+ZcMU~8NaAi<&g2JOy(9fV$NxlA-0v$8Nz2tSuwNW)7jiXrI7UJx0m!nmQ?wg*&>xtLlVfC"
    b"Wd@?)Ix59lvI@qu<tn#(Or|(<L0jWSwuO>YY`w&T4=ubF=v}pgn?}nL9AdqP<IC=J<<cc?)FxD7BP_~Ka&LmmR2eX>OI}?r>fLqi"
    b"Ju^lYzVuU4m2$-DNK-;R032U+C5NnVUreaAvK;z=B6(^Sp267#?l@?`8_SpJd0(E>sqB0ne*hP+m4Twh5Mm0lKTi7o<*XiCfEC6G"
    b"LJhR6cat&SNq9_nyZIGGWy{L4a=2pl@^V;k+xFm~3L)W)t3udc^osl8vZR2?2-`h6_Jx~Sxw8R|M54+{Y@?cxVGTzWSdlaSRJU+W"
    b"VMtuSJ<#!|O9-7%c$CWDlN4MW93{%ch5kT4q{}8FjmM``(gUscY{;+xzST``<cE4_BIthvTkath1mkhEkvrfWq=leoFs2C)h9zz1"
    b"!jQm>=YnO*WZWj3VUyxfb<Ua%+Y)0SCm^qby36eX)OS*NXy5pu$u@3Rx)}PQ+i~7a!O5XYt*@HbZ*>arAHZfAczv%x@dBT}S3GS6"
    b"K(|(jp^JxJkb5+Tak$Scrwa`7AP8E1gO-eKbpd;J*?J?BCsSoE8f}$eg@z20zcnfyjZReq<Pu%_)Y35>d-0yZU$`>Te35Ip3;yA0"
    b"B|mG8r!#7xkF3uxf;8%B4;;RJAwXAP=L77o-#T>iv*tE&`Clxon+}JtjX8Zg$fnjd=jmSqdq~&1-NSfmM@|8GPUXm8IJUYGUrQY0"
    b"%}J{E@1f(PZ!p<G8FQ8Pjbc+LHl6kOf3?rNCV~$ZilM(wZMKA3>;ESGjI@#(A508SQSHRxNva#}6)U<6_aSsAp_qgs4#o5_pM-G;"
    b"W`(nO3g2^lKSGJ?PGt3SlfkZt)C|sUe&x}AhkM~Z@nrhpXrm!v{bP;Si&L}h`O4I}<S?oCADslPzrx0lYqGm%Oq;ERS~)GAu?Ca!"
    b"@s#5*%mJT*7^!%4A3)0kL4rih^ZYE`|0_c1a2+l&HpqfWIC;$Du)es42mtmP8g#qd-Xi19?Q-Dqs4C%02I!DOBHX=|1g{+L8kct`"
    b"lGH5kZZB}BdBXNf#A(O@m99*s!B*Blmgr#AW&KqJ8Q(F9>Bd<B*irBy271B&^twia=O<LmB0Rj~N4&rXQ))#R!v{Q!kvpg*40;)r"
    b"Ge$iz+ecG43b)?BP)h>@6aWAK2mk;8AplR!2ZWmj006iX001Na004Alb98erZ*y~FF)}hQbY*jNUvqSCV{2b#X>x6MVRB_IaCxm*"
    b"TT|mU6n@XI(CEpY3Em{Il<rJA<q}%jE-(qS4@|02Y$Z{#Ew3aK(qG?mWIM49gfQLA5U_P_`t+TPpp=fqLJMQ0N(o<ZnHo#%QV_dR"
    b"M9t?ilsqOklgT+bk2#2iq#q0h2Rx4mJPK<9N@=GflT2w#l<Ca1N=U}-GL|z^zP^RWN<`;rwyqwG)p=+O9lOqisWc|=I~LbG5hmlI"
    b"sO0lhS}TmLp8o|WozB_l`utZiEKCRR&CtIG#y#}xF*cX6V9XC-rz(CDo*!gfi`1Hj!IXR=)G8I5PpMGKn2>2{!Y4KpX}Aos^@{p_"
    b"=X5d|-A%xUGJ!~+q*iIL5Z0sDqZ>qr^#=pygxJN^nEIWwt80*^&R&IBFq0|m{C0Kza^)Wx0*alVs|^O`QD*mP3@76izPp4@ge9-~"
    b"BUZUX+Z-5rB0P-<8ZHkCf(r2n$;7Jg@lxt!1sL3cGvjUC;^R3t!vE4C@QK8nfbM<f84=IRm-xX)=Va&(w~WyTEMenKDU9HS6oAm#"
    b"c!(8`oP(|-PR)%LHrFX}2mC-$jv;Qi`7q1r)I<3$u`&^wnUKd~csTI4mT^x^MsU&+7TKJKR_QgH0}e|D_%JQtHLyZ}SX!_VGNHX&"
    b"@oY7y!ZylCKsFPhtp~$o!WV*0H%f&Qz^F@PI#;Yft2E_R00JdpQ?oTh>H*K1$^c!dT!7e6hF5PWyJb9dZAag79(%P=HimbISK&TT"
    b"o@LA|`QY<0oo*v(zTexBixchqaCCUw+o}P0us5f?VFE(4!!W40JkQ}^W3S&OUhla#=zZ?>PI_J6f1t*4n>%OpY&<&s{r2YS`i{P1"
    b"(O8k0F6r$d=J_C3y8N-%W?Z5oIhP_TIKfuZF4+^0WyC@q8W!?2RhEfo5$0C3$>wwb5QK|s&DZa7#VI@-^rz(SA?a^pcWj127d`^F"
    b"t@7wkSF~G5cgbMTb=5O~hz<u{VdHau@MT&j(oPefdnd2h_%b-2?&9Jr8H5ypTz2|CE?MYF(yra{-9pi*9UNj=H#+9h2m?(_JXfZx"
    b"(l*jsX=fwLXE782OzpBpiZ~Xu20DJ;&+RhA)@kSIW2#muOA@JEQCUIoVsp%n3~L7UxmkbO=l*^g%yI(~NJ04PBZ!Q#p<VJkwhj)Y"
    b"(Sb_ibsGUN8@S->=|qkiDe-Z4ZnxxoGT!BG(Chcl3t!JY{2X4K{2!;-S;_eH>uWx7|DJQxKY}mtx`VHEg*qg2VZ-I{PUoU11$_+q"
    b"__9ronNs)#1t3(Zh51To<4BV7C%NEO6fGzbX$}%e0!yaN3~X|E@*7HYH=Wh5wMv|bQ0!sLA=gf^QhI#`;o*-@=1M!0P|pj~wVnk_"
    b"&<z1ZTr5pC0jvRpoA(Ow2Rbjaj`bNN4Q^XR_2$shz2vcZRk^>1@|C$(=~jCd!$2ckGdC*Tp;w$}rN*Hoqc{u}VdQ?n>A0TZ(PHGC"
    b"uL3vj5&~6^0!5Dw2ED;CAqm&t4Bb`cO6(qbU>BRVK)cn;{`TdbCbU>c=sVi9&D0h?(oxF>TBAjS1CL_eC4dUD!1HK=+y4{hD1|Rn"
    b"W&`RYN*7S}aA~qm!|HVd`^LwEy9SPPsBxMC_6uTA@sHcf!rTZZxJ<MR`n%~@R>L5}OAIg|0qS@VzTYH4B?fcgqt{$2`99oWa?%3i"
    b"JCU!EEiT`o8^|ZIugY6=1%ALt!hsN2B|TX5cN?s*SaQP_ITk5pB5!}dcHz`gb8D|&YTmj>-Hj%9?3ep1WJKe_Q!O}t-aV3HN^m{B"
    b"91k`%cack$sTEuaipd`6P}E!i91^SCbR<m{m(x{^WH702=lnCg141y<8U$9ao0J5NAkQMG<=$@KQINSyOjYmP9d(nPts_8js}>8m"
    b"y1L!$VI60cf>rO-z*0EK!tES;@-F8qt!CwTF9+PV3xHgodwU<-*nq{12ce^eg=-J>f#X`bxtlg>Gu^`)GQey7OTk;o2+R**y^HnE"
    b"tdk)WIv*X(U?Y$8<t}z4#cr@pz6(-rS&K9RW<Oyy-VsCUwF-9Esk^!pL&tDg*L%BCpn;po1-ZB<msjJjf1Qp;r3vRbfT=BU$Ahm-"
    b"sD(&j;LR`{0l?zOUPfQ!W08M=%|1-{085)nFK=@#@nQtol{Wil;MSHC6j808O6Ya*D>Wkm6tr4nne50pVK5RVf-y2263SQtvm#@("
    b"P}@{cd<zQy0Z>Z=1QY-O00;m803iTn24pwN1ONa+4gdf-0001VWpi|MFLr5UWp7_;Zggd5a$$63WM6W0Y%gJKbaQ!bV{&0_Uu<b^"
    b"Wny(^Ut(owVRmV6axQarrC0rL;x-umoxj4c=?WUOg!WEb+i2q`t*UVp0i9Nzs>mS@wQ8Kyaf&$gkKb$O`vVSXQL8xi<Hzr}U(U|Z"
    b"Vs`UyZ$eju2c&oJ5H6`piMT{}vq|s#wBPeYk6}qf<LnGA$BSj}VLEy0BAdM6cj^hu*bc2c9!P;HCk`6zR?OqT^$)^K20OkIc!M^c"
    b"L)fY2c%cD;zv;sg-E&FUNr2u7cRYatx(VSd>T$%VEwI>i5$29Ub5A0Nyn~#8TJxUgx|(ef`o1S*faD9TNN@EDTRA~?=(<Gc-D<@+"
    b"9Sl(Lf*o($+u-0;FZh@dDG9<t;9a2U<^(%uTR~xV<uOJBkR|A<mDyy1Kt&z^Z5M5b#DT;%WmN7o+3oCZh=dnP%Gbb1w8U>AX3Ct7"
    b"CVvb_s<9{NnsUsPjflY3#;wsFxnLAm!`^|&(Tk^z1{gDBByZkd+6@GckKuzzrMTk=5(E}rF=5$eYx*!9x4L^kf~*y0G<g{PZB$U;"
    b"&ef|$IJOzFDEC8YVMRFqHk=#-wvPjY=?<eQn2tNdv7$JzT)d%d2VzG7haljpDl&g#$(>KkR%WdVh=-f4CmgVrdC~vlOE;UaqlpsU"
    b"^TB1x7nTZZvvu=0oLIAm`Le<cN`cq#VK*e8!)_1`WSJBmE8zMSobPRkutMJoIptJR2%I0pF<ZC8$)bApmO2vB0yH-U-So>=Uv)^p"
    b"4K89FpkQ2!vUiezTNP`ggQD2f!2s)!8sF1Xd&Xt|ISbbAUZh<_+7+aZrG7Vh8}-YCCji2YbTmju=X=gi<cwUo4`k;+Rr$7paM&BY"
    b"tIH}tKsfcP3Lk3?1&1-kQTVQMrPlAJ!zxHPkv#exFGnd@r}<l=b_{_KEUEogOEOSPWVHfOWf(L%R~nMr9rNpK``*9IGO=eom%+s_"
    b"uxynGSFv7_tW}AKKEa!q>6k>5`|0@W<1I3i_(i6P1{dhlr!4f<lrd0K+3{*lr9RAR%G#%pxN1j|yNau>Y-&tg-VQR?mC@4X`s$en"
    b"RgAG1S;P5!_>@>9QU3R;?t{;VRo}1P*QeQVvDjw<yM#IRgo1uYZEv@89ybgn&t89Z(8tFCDwL->AJkJlPUqvh`^9oRAK&~$G*m9;"
    b"1z8|T;-J>m8#*oM6jC<oqIR>Lg!RWq>QtpeQhrf0i}#XdX(pu@9R;vAyY$pjE*we>#oMo$zy8Y5LW9vvueO||NvUd@MtO7nMb=Di"
    b"vQEh`>iN|LpRl&kZ9VcJ>I|VH9Zr^ur|D=u{H7XJm#)J|{#IO$)B~MGI)<*RP0julz0QnqMNRsf(TNKceKt?}+2*VqnYmf0h$%|Z"
    b">j4f_`>N`xT0^R_1R)W$j?j6kMmOYP05Vga>u9$E`(SivQF9b&RW;8~oQP^X8s+w<Ev9OSp&vedk40cxXm`<HZQldrI=MQ__EdqU"
    b"Zzbie;tizzr|&T}YNk%?9N`SzT=xR%kdj|iHsn2`&Tpp`3(iTd@QyCt`Z_Hh82Kh`CZ4a&=)x|$pjLllpZ-QgfBP6cl|TQFnub<0"
    b"x}EDnJ&U<(Gwq753J?guYcn#+&&t)GS!abVbKK9>3{h|RkA8zR{sT};0|XQR000O8001EXDf5{8KMDW<q!$1HDgXcgbY*jNb1!yj"
    b"WMyw(X>N37XL4b5Wn^D+bZjqjb#7mCbZ=v8F)}hPaCx0rZF8eI68`RAq2sP<@Qy<Ozd^S6kV!l<sm)C0;>_G##aWe*gv|s43nGax"
    b"mH&P%2{2Ba-0k@T2BB_sx1R2Pgkcz$Rf@!lqc~+e=Wt2I0ZlS`i|%5^GbDH^5LuEqg?~AbKM*R=#e9B(?i|Z?(dE^-Wf(@U7q9cI"
    b"fXT%&Cq>Dd=M^beNgOthS=oz<Y>jdv<S?p-zrkZOrD$bAl0UQ$RhSnU<z?B72)@pvIN`nC=h@{91xkyFu^hv=Zxy`Ek~?npEwBhY"
    b">q)cm$;Fp1XIC)W;GS(qwm)W^PyF$S483SFc0)U4wg)55n3K@4ZDRE1R~IM0;Sc8*ALbzV*hBC$#9cnMZ5M+-sess7cg7JiY<J>N"
    b"K8<`goDep2Id>;hJDNlxbw?A=i6TC6Y-eN)w3d>RlxFE2F9a{Nis_I~#?E-+v2e)UDFrj>)Z?IX!XlsZkVS+{hSNrc+Nvc_wX{F7"
    b"CliMcU6+T>*oi_mp)R$_*tbJMDV=cQ+OFd?(n*~1u!^wA^4bIHMv>>ZV`n%WjaX!l$1V+BZ|HF9`_oYvhCbs{{!D=u9{Zln8KWem"
    b")b%5qkLbt)TWADIm_4)!jmXIJTj6|-*Ht2LnP>$L9nx_$WX!ewDV?|xb!?CF$;b;wt~2Ff=nZ{m=)F+jJ&duhb#M}S{)CO0=d);H"
    b"gTWqQ_K4WN9Wl82Y&y27(*`gh0!yUx0>>#$D#lB#2*Nf395^GN*rDqX*CP&@Oo`8jwhPe>J&#XA5`v<q-nY-k^O?kl=?u`=9w5LD"
    b"Tzr3kTzNNC7vJyqdOgM?1X~_QF=x0CiCN{PC^%X7kCaI;1d5tLbchTXG1RLlD^N<-d;qzab1FE4>_r`fS}`O>Y1W$Lj}bwnT~h0z"
    b"5|+t97!Eh!w%KndhDjFUn8DmSZLM-e95XWH3-p-q)RemVPYc_yIN+8+cA@ubfxflk4=i3n96K80s8#xxptX2wnsS!JB}YF<Qt??)"
    b"WCg7ED2;qN+Pc`OIG<vHv^~w+rvX}K0zK9%JsEoaf{Ut1Wi0E66Gn1@?+cRWyl4U>_=AwaQ8feto$@RzODcB-tIWax@LQ|AGwPs8"
    b"0aH02r^~>oM0DWQE7BE7ApmWSQ0O{5MBmQ7ex04RPB<<yN3I{*(X=mN_HqWeY1ZYbU!zp%vR36LrT9K(Q0Y4N{Q<Jn6IACIN?zw4"
    b"R@jO5|D|KFNR3@B&5e~*Ya)SwB?!!+`;OUCQ#(u;gIIS*3TQLtu3HazR^rSoALPVM{jiY_P{gGjkO)}_U>m&f=6@G`-G>KEMS;uJ"
    b"nv}Q7*3I()eXD(Rw2yCuL^LsU-i10E0<UGVXvy03r#7FV1+21S0Eo>KLirk+l}zdyPA?N0vPz=RqFI#+Q%m<{f;s;+vyRtcysWaS"
    b"tbrIq?^+f_#93OKafBZAO_N8REK#f0R+@XP-bp+;xz4;aE7l~5|IM+idQfk(0;gPH#%V(I>ZMs`RY7^}=3mi|W+ob2_Rs~bKOx&o"
    b"RHZqgw@?%A<AS4(21Lp-UZ&EH(n9CiJuhlilDUZc48fAJqyR8Vxgru7DtRu&WjXz$itk7wV-F2k#Hoss)>&FgQ+Kfd6~^zTvSD#O"
    b"JhB%z$ef?!>+_QvJiof^FRmBty&Ue#>hf;!c>Vh#y?MWQ>i_yTqpdsxr1ns1;}%dHD6rc#AhgE9`E`+MBhbQyd5ht%#sKM94N#Pj"
    b"Wf_3%m+$9SXXj^MXL<_&AzCqj!rg-61t5%BQ(+aeOExM_rH~X*QWM$SWjIPffEtpbAe(L!O5?R1hagMVrOIfW=9MUA`vH%#Ow?Np"
    b"?v^4Jl~S}@GhebI(@>!fqZkMmGzS?3qu|T#NWW83_Oi2D$+dfA-=OmoJU{;O?R++Gb-jGif1awk^_p421^}n~zRc4dM_y*D-mAS0"
    b"_>Eqok^A?G6hgv~Ql10&Nh&FG5>se`iVm}?APKr7MNGnkTidMZC@Cbg0rUuj0P<mzHL&ZX1ncR_LRXL?B)KP>QZ`q53*!Rz8p;E}"
    b"!s=EY?M_{LAP#@J@a(Z$Mp5^CV~0D)Aru6A0I{=N8{t1wXIc%W#ALfK_XTXA-k93crrx!C4z*(MmepBs4IRhSN*foRg9Pye;sbE#"
    b"H|y^Bqkj$Dp7Fa@DTMtM>UvWrVZmuu0Ku$MlV<BRNx^|6TMm$j*F3A5M7)p1N{(9@oB<(6jF%27$7L}H4Cs4(g&W09J1|$zI)0`)"
    b"x>-N7xLsNDL?!!NAWEuo)uD`a6u0L+YsdalFt9w(!s?M1MbMc&zdF76e%1OIG`?C|v7{hPctCH%u~lF&i;EowzL%qK50={K7HS}%"
    b"{VpLxAva3k$agUmAZy8mY5bU7o}C|GU0lj?(+U~=wqmD%n0EZFqTOmjby!dgkXq+rQ-`<q#aiFO)zrt|GPo)#b!>=BfwSA-BLNWV"
    b"`FR0}4ti^M!9dCNJD>y18@elKb}FehR3ia1JEv;dk6<&^Lj5hYnuEG^#pTJJ6q{2hM--ggn9wJp_#tR$_kmi(aoqzAvIvrncVi*5"
    b"sy^xKcU$1p#9sDNozQP^`R792w10L?crDv&l+@h~R(-SOwIa=q1?c*hcC#V62M3fI>YqPweG^u3!qn|gd3Dw8Kho?V0veih2z2KM"
    b"VhOOuiY%292M!Sjt}V~H$avpAft&B|UR5Bn`~c``l_(YagQ#rz^nE_Vl5~9d{xNX$(0umo`11H_hEL7`J@deMb(t@KO-W^-S~eS&"
    b"g+C1mwSzMQ%7uCZHS!e&Cm+v`Kh4#ur@*{E|Leo$*(p#j{N?zcf$O1z)337&g-!)z0M&j|<TCYc!`i=Wx9`>2@~l{YRFYQfsDRvI"
    b"`!zzc{X`ua-&7){Nh0Jq1t<(|zQu%mMegFP&<b{D%VOWoV--o%=Q@k#xzWGr)X);FP^@xq2av@<YEuZaU;v`%j_jS@t99%)T3sh1"
    b"W6RBz1{4uUZ-&fAEd(4Fh&4x#+oj&MOTBwCUe<}N;rh(3)O0!pkt8TUQlK4$JfW3P^kJLwfS|)4uRykyl$|wSky5o*{oQ8QPcRd7"
    b"Zmo|DH61^yzax9do>bJH+5R%<iVJKFh0Tlr`AW+{mBvt%waO=*@hm3GGy|SMjhnhv`}S^x+E~;#vX(R}2gu&LU22J-V?5gS!l2nR"
    b"wOjl4rrr}<kw3ktqAxDAQ5eElvJs3GPs4ak;uPbWps7#6vLZL1g{|XaS;-UHH}wWiJ0&gRT#}*yW0p~j`yEM(FosDjVj4{c1|!8L"
    b"=Yebk1GM5v9vCMpPH&;lqbx#eQv6YR<3kAo-LQ-|wAS0aPw7{Fk66>I6l@@ia=^L@yM_>mH^(5*sTzS^Mg7Tjnon%Hk<T|k*VeNK"
    b"U<eW+^1ZcXA?mTABK_Wf08mQ<1QY-O00;m803iTpT>OaG0RRAq0{{Ra0001VWpi|MFLr5UWp7_{bZjqdaBW|0b!>EBZEs{{Y%X(l"
    b"eUf2o+b|G@zx!9b_4Xmz>?S5#Nz-|Zts?}IE|3NWqZHY`B%-n;BpDOvkDna7B+I%Pgt<H2d#@gDFu-bg`!k;NoTR0AR*-aj!^uoA"
    b"UC!gt<uFzz7R-?e1_Ruab+M9S4_jrH94bo%vOV06;A#bJR8i%QD~TVg)i;!ta9j&7h}tl%$=J(AXeJ#Atf%oX8D5Prz}0y4;d&Us"
    b"u}l!g6G&!^s=azAX<^7QF0ojB^%|v5`inxBkIf9c=>^ctu#&vhL%QaL+p%;U9iuG$coOOKIy!ICT$A9E(&Vp_A#KQdKCF3O8m{kF"
    b"v+3RU+pv{%drfILUoIXO>-l|`+;QpBFbw)VE_LOQ3za`bXoFuzmvJ%~KA>QZF+caboE^*AOEb%biM-wu$q4ok*sAo+s&Y-;(Dp<@"
    b"w+i0BXVt$6P;*142Hu|!>!>4bUEy6j{-$xq9cKa=ZMh5pzCrI49WGKNcz%8bT2nf5^LKoE^BsNSGhQ{-$J>pcFM3H7R?=2lE93lf"
    b"c;4`<Kq72jMY0IMM9uaVUwT^k<=j#Wz5j>bhF)XQcK?e5$U~+o|2HdF(itV}VO+-(pVAjx|00Tba`MQB&Z<A{8VA1tP)h>@6aWAK"
    b"2mk;8ApjuMm3RV10RS%j0{|TW004AvZ)|ffZe?$8b8}-~a%pp8c3)y;ZewUJaCvv!z3X-w$+9r`-%nBB?$rh??jQ-v#_MpCge@cl"
    b"lHInBcdY^nC>to60ttEV-fJFW9%9aG%z2Y}l8H-ZRn`q~_dc_}HFVpCs=P!-Mn*<NMnwLiWnN{pp*^w|lQV6z9%m}}<i#)AwQ1k<"
    b"`wh*3H#0Lcwq~aGXsy;8W2UW5XRQs)#c--6>(+X_S!}gJwxZ=Usxr1#^Cx2k<qO&EHkHNJZ13rKW;j!5HLG=3=A&gkX~trt&CSKe"
    b"(eVA{P5(~o+%#KP{j|2Q*V@X2KHci}X1(03vC&?;-^hH_md0vrL5ax*!D@8xslC?Kx#nz^OMA6`0|T5dXXe_}&bt@2T&>y2T{b&y"
    b"&75y$#@ezM+V#zywp`hd*2o-XmC?`bg*~>0Q_EawOMA1@K3R*A{p4uL?DF|3rTstu$N#C#jDfu}*0u$}b?>jb*231z?ef3>Yh}Tp"
    b"*2c`l7F*l@{;%PNI-A-nN1Iubg{hrs-RJcbo|UvC?e4p^SVKpfh4uT!#JXwCF&2(yEgWbDKs7fjY^z}oEp3s&;dX0%C~s>2{a@}_"
    b"Xt4kNf5B)+8xL(XoI<ux)D{-h;8`#x0NdaG_BT0P`s<NOF>-TqK(Am#rX0{Kf@rlFQh##%tLN;C7Z)pgvj8MQ3C$h@>TqVbMd#Vc"
    b"{tka>##$>EUk~!*(_+4GS{c8tn6FO;r^eu<G#;P6eqAb?qmz8`<hXQl_F}o2Edc;M57hO=T-lkG<qV(kN2_<E_db@2ttx<Gs!uxf"
    b"B>SRokJmK#nYH+CuFf=jk%75fYQ0)V%Wn&L_++#2rB*sW&jOLIHA5TN#%cs)Px!P~gr67I90^I|L2HJi>8nTnAzw`aoil47-ico?"
    b"#w&Xc6Ed5bge#azE<G|~hDBNW{^CXNqYhx{^;*BBRV8%tX}|r2pVrF!uzz#kYqa#nO{deogExsoF`9UR7}7hn{s(GsEIu#lH?>|<"
    b"@Ahua+gI3E0*OJdx9`sHuYc3Kjk;dYD~T89pF(BeQ9&;h_1b+iK>)Y<tvmf=t8sVJgF@=Sj-ba%{>6(IBXg{MvxfR`H7uMYN5<Mn"
    b"oxRZD1K94FW5gE_QKQkmyGsKtS!)e}e4`N`8cxmOcV{!#Hje3NTN`MO-)C{Iu$8qjn3>gwuk>SVue3)b$d$2}n91VtiRcSI!|J2^"
    b"9SiDS!HQChizbKf-W5`RhcT4%70nuJ!<PlkoH+mzyl@Ls?^$EHG#8`fFh$Q{pjF1U2a_=aB7p92_zFZT>}UloR#JbbrXKL;->G=&"
    b"W%2l!hqW@-o7Dn~3w*+&Tms&7+i`|EAUA|oW0bKMvuEvn8~FNW;FxR8hQC*jfNEICt!}x|Djerp-A2D~0=(CJ1a4#yOP$%q$b`i}"
    b"jon>+gjN5HSVvatPRDQsU1#VgwD@GLr$FcfYn^bk+6*|Gq4jUhkzYI56ty%pk<^F4e9f`7)hq{Uz`}vDYZD-y8*6B8ge%2f8n|W#"
    b"&#?ROzJLthftO>;oQ<5U94Gw?bAv@Jhj`~=Xc98gR6C^s^6@P&rMFdWW-b_0_@nZwkS~_$FK<Rxh6PjH1IF`sZfs`jWP&hg{lM9S"
    b"X|YC$l<XB-dN`|m)&5si8(_Kr%*+20`&*nW4470i2Z(o&w{8|<4>M&KL*TFLDr^*4<SjZ4h`@iSoE3^+(}|h2Ue8PqAQ~tRjcVeT"
    b"lf6S*nL`_xAlL8@kzYA-ZLN)oQ~k#u^d0y;kW{r$bSYd}Ow^XLpa3#1e{`a~^X9<6;-aAgzPlJ2$RCgprzTRSfKGsv#<{7wJUY8s"
    b"ERErJ9Wj<nyuEBE(nJjmfL9YJWwowKuvAcKt`#sdR21n5dc#2?9u9#WAs*ls>0ss2W;wHPC|F+^f<UrlAtP(JPC|()4ozU00N`=r"
    b"Un$@Cod@{qYc=T=@?NX;kMNZw6n=qp>#YcYQNZ$$DSUlMAecnjmC!3}ir*FYk=Gg?!<IbZ#f&Y@Ee8cnSjr2K7aF~WKn6-3xD!<U"
    b"d&R?9ruY^4u***^WPjl`ktv=jO9FwDE$)NSWoiH#aUlT_GTODdrTOraGg1QaoWrR>4ts8{4TLulphccvcS7Blv=vlogjDX#o6WB("
    b"NC*y<%>o%Y$dHqR1Tdn5mYD>KS^@4ohq>|i5K-FdInWSqN!;ZM7N4~g9cD*BD<d<RFr1-fDQ%eBp}AaZ_X`W(H>p%>wE~&|o)0e%"
    b"fph_KU9I0}w-rQcBzi#u%r!ykOOwc3rO7L%()2IvJp-3hl4uAdk`NnV0x6R!iKn<N(nH#^BIi1W;EmP9T<5qg&@)Ji3G?>goMSg%"
    b"C3M7s0FFZOD8DVDaF{0+5+nlH1ZeNUML_FeYHpK>eE3s<|9qqn4LbuZb_B8Ohe0<+qZRDNRS5$_JqHDY$yB^Q6aTtH5W`!H?J99O"
    b"*fn6aRjFrE)<9GM6(Yk>3~f+9tcAIHLmC?jCZOjf(moo|2vt>=iKRi$0hzDriRD>-!mqP{pOG~IWh$8pHUv{OSsC-Wxni;@q|zf$"
    b"S%+rTBPd-wp&x0vJ&J#W4WfcKSy}7nY63L3ej-ggt(y2XU*0BumAolf3kvDRY+^&j>Aac%_LwQ0<l6O4rr*56-P$KFd*ZSx8i$a?"
    b"z#}E<VoMNnBZlQ7k!CT38c`??wOnZzZimZ_PNj6f?8+c6e{O&*ot8SQKCo@?X`s5XSx-S31qE~ctb@2@ffOi<{=NZ$MfuIJE|G;f"
    b"C|2=fDbEngB1qCmheDWUex*Akt?CPF0CKoK1aa2_su9wp5Ex3uGzh9&oh=j9q9;On!gotipEYhY!;PX+X&UpiHZUBP!#fr{f?~r*"
    b"GP^k0;ZO+PjpyOa25tYN=8^-7%!W37UfO^U2Y#U3)&2-ebZyN*JO^qRnJ7g-*C0>};am)Tf-)x60f~g{F(8EJV2RCynFU|sN*kK1"
    b"HDMIFvH_gpN$b_m|Afe$M*)<Dr?-AN!~OB@KpDItCqvBD3Wf?G=eTvh)XJ!KJf`r9In;2oa_kjzE%68jUPYLV)yjBIa`mSvshw2#"
    b"t!T>w?YsG0WpRT`<Z{4*-@Vh4<yT35^0JUhrCt_}Jspo8A5}e_5%(W{2+d_dY0^nzPNv?4`oqrvXy&`7{Q~23jaxKtFkvf`S+msO"
    b"8~~mtU(TZ1E20F(oH{DL^N4ugt{cX^pqH672Yt`m-k*RAR`Wg$ducls8ID}tpd64#04hL&_EJk0-oBN^17&36|Ewkt!#${XZ}G9)"
    b"UZ}b7q`;uEz@1PA$G);_TL_m$PpI^<5q^v4Ow)G841)J{*t|fVG)KB5M(!^oh%d<Ce4mv$hkXx3MYpo}H^YtWtn3W!rCCi}e(v7f"
    b"UAFq|z79(oO-J3U)?G`7g$(;p95+r0eu#UJU>-o3i?KD)nSUf*rkF-+qqBy8V9zvZ1CifV?GO0HN95Pf$em!zn;{Pe>O_%ZhAf8L"
    b"eWQ(RP!3qi8Uuy(YMmTRoe8{lxkUT1!g#3Tw<HjGoxd%4zX^c11$uyGkGx{9loIc7HMj%XDH}Bi37ZugU13j_{8XrSeg+gaNJ-;Q"
    b"j8O_-?=Va$wkQKcxu3H|F`!j<oDYPOvt5Ys0H=o@EaCa30kE~pJTAMB1~Ys3y~<rbP_0*9S7+SLQ6Z%~{OTLOi!f^F>`*J2AP{(k"
    b"QgMDSWAn`_j}_-uYJq6H#vOI5{W?ngO7DFPfX64+3~00NV!`#Z+W1$CJJKqE3o-<(@cCx0({ra<IPn(Dl}%Ox10`U`#B+p4f-6Hb"
    b"CMl0BZm>JsGt#c%FWAMfm=GV%X*g`R!fkwR8qQ`##(Lo0X>YCJGt!?xrqEcv)fP}!8ttGqo|eG!lxi|)@nbCQ_$+iNpwG>@y?U05"
    b"78hXe?n*<^ZlCzzp~^2qlu(B7kcYp@`PV0GM^I7twkQP)Z%Mx^9w=SFq&t8<nDWR4Ep|??;kU}d@q@9i8@CN@ZQGhNh0XhaN3MYs"
    b"y;+j<J4`>O&IH9L{Y&ugk3JLi9H?aU6C)5E<kP&4<Hq9Q8VBV<l~+w@)OBDCtca_uX-C7NuxOos$u5Y&g$L!a)H8*T5wns&u7>K^"
    b"Kr>laA2MFyOyR4-0=bO2n5?Hx^&ua6H2~GB3fK}*AuLk-6$A1UsnQYf+Oq(MtX6rDekQpD)y`xY=GQ>?@*^O8prT)^{+~xgXE;##"
    b"Kw*5`E>mE^-=<fA3k5|)e=qM46%U24VJVSuL``Ip{z@6&ev|gUOsUvmyM`iL#0d(LIF#x3h$7g^*VNwyojwE#eHAN)1S+=q<2YPX"
    b"6^S#4vzcq)D;qkFWlaFI$ceIl41K#E?<NVqtZ;z%$G|H1WT_y$J+f@fn!`w1AA+^3N<)f}QKi4*<z3n;NYCTGc9?%efn7!l-<;}b"
    b"Sg9tEb&%mkcMUK4(w;pp?73ykstM$*iS!DT@zDmvZnScRj4$3t2<P2e@2*|D0;&A^ynS)stKGG4uJvB)0{<a#y?d{BTAiET=N*mx"
    b"q)jCiI5@=WsORWtGGq(K+*nv+K#eDgu!)vk1qRllh-J&EH0a1S5S_3gp=3aZN2Ov0bXn5WgiOGONft;tqIJ!HDl2h9j+P2fI}lcr"
    b"Hz-^@BY(v<T;mT3MS{R)AkCO~iVt9|*{GrkG$2(oYg~-*bRS{JNKi*w`?B?$bQakslt_f6H6-HQ8Uji`a)k2@`OM&`?7=s{cHo3V"
    b"t7`v9u=O)>#^>svZhB1}VJj6AX)QsM>lpBsydFA@2tuGj#=wF?)@)fSnphFfZgnx*#F=s&A5kC5m}~tJK(bd{RyoXvwqPOBl62ca"
    b"&xAkR%?H%>w6`0|v1LJPn>)$Camn-2!)6wCog`FFrBE`Z0|$J~8zl*LqTmA*BKtPI+AGbgGr*P-U~wR*oM{QPvxq&|d^Bf(e;+Uj"
    b"5^xtd=Q<To<vuJg%>T(m|MNAd)pzX%;=0$W-?y*s^!w|NtzP@Q-D>W(up@+CPpV=4jpnXlpRrRSNZLF-xcu-BHr5Pz^_&bch_ayD"
    b"$Ue9nd$R(VxCxhlL5g1hNNZd17V@7qN30eG3B=pkaB5hvw}|B<MS6F7l`>!V!RHoLF({7I4upuAB@YyV0=5wWldsg*ET3!bomREh"
    b"Ua*+kdU}p$8hr=K4Sx1@hdhk*IH{=6=`<)5GnDD1LZP16p?>H9-D5w&^SP|EoLOrsk(7+;(1W^o_#_R{VO{WyPAH0ebfsEfO;9bX"
    b"8tqsvqd~}U`4NOZzJiFQw@?aeirK_RSrV=I927VtA=+3xC*8BWM7~fgm5)zOE3b{g5Vpozz0qu)C#cJz?C+s)_I2+GYFkW#9J&OF"
    b"PE?IC`uVkP&UYWC(ve&6D9?q!Ei7i{BXY!_IXVr3XfD_hG&nIX+e4WOVM=LlwPQ)8@)0l?{t9Y}cEs<U&D?$eQUkT{5Qa^gF>Eop"
    b"xFdM{uoNi8jkNaNS|F-i2+~1!0P&`9R)Tklfi=P9E*_SArXp^tsue;;X)z<Qr>lkWIC!*v80P(y;L-fuN>S&{nF3rs1RTp-09%>J"
    b"nh_(tIe2ZQa=EgcHu2=B3=Bru$`65FLXAS5>?rqSjn-2lMRVlPK`kg0_QoM!OJaqA5i$VMye?*<d{+7TaCQbtutMIj?hmCKF+(Uk"
    b"(3%b&Qw#ne_=185plI~!JBW!1rwy1ic7j2#8O0%1I*O1=0h1V3JVc+W;t{=vb3t*+%9}V>*eiB2FYRB}pki?S;3+4Hn;-z4`Q<7h"
    b"!l|;`A8wVbP-%D9ix8aBepzJaSw-lh2n1>WMw||!=Z{nfR!<ugI8OtY15R5FO12@G{=Cz`?z3svBb$9@cO7wSTJRv-eXyz~P$|5<"
    b"uU)Z_nbr<C<YrFjVuDY*hfvQ^38;rh$8+9Ed<WQcP@{^dNd8jT7?@Mz(Xv->f`^XIW=K4Nj%!%oTs`WWQZXry^aOMZ*dkotWUnMT"
    b"MVh1JB28*twNw<fpm<eF7VuOLU!=5*Fd(_jWqhx3>C=%Sode=CtN{uK*`Cm3uVA9SaXi1-T8G_c&8>mX--5HURrn2=G#uQ{fj%fS"
    b"03FU>0hf8DO+nWr|8qCcz&*19`TGW#?)62h4@)uW&U{ih#-ug+QiLxFoQ+jNp|hm>j=xl((6_ZQ(KiN~jspb?vb7?9NidxtgI?LQ"
    b"VBv!7y1-ozSHp0TqAXIzB35yzJEL%^vMhBXOJQ_{9WFSM1x+ltv}_%1Vrw&8(v&5~vgB+S>bWR~P^5t;oFT9xdjT}L4r8$_3zy4O"
    b"*ba}RB8ybGz2z*3wMt&jm?6FiByX*yESh@Z+R$~fBk6k5F=t~%T)>}M(64<Gu(CC${3X9H?5D+nWyyPcbYNj%(zcG8r^%Za#V3H?"
    b"w1ov-C9jr<@=q&kP0EDu1$N)6?4qhYeD&~vrUW`lBSa{&T!gEz>${wn@_bSaD}WbrS)xO_{C?!s^9LcQgWo4w+%NFx3ZO?p##qBF"
    b"|C+CCwdAiOp{^ygU$tZac=a5DxRC@Yqe9~00w*YlhJZgbDGoyN<W0y!&}a*9B>f1ay6w2CWGX~z4^Z<A{v5ewz6yOXg4Uu74-)@b"
    b"NNBITUZN=P(5fyzh^FwwaUX5CCmy)5qsNOloTkndCL0o$g%8qR!hu#JWMZ+!Kxe^;zP1;pHx2{#KF5h1L|S{5)@a#Ou?}qDCWvTa"
    b"*Y**=gz7C*zx?^m+b!`iLoBUQg|t>oYeC1Fcui!0!FNKGr<N3H9YA3BeN;S(K1BVh6-kTs-j@UK_k(c1Fen&qB(S9{GCJP<b+mhh"
    b"0eJr=UJxLXU5iRN+EC!2=_H>yn9(rVC}ygvk1?YM3(h{vBHoe<wSd&Hcuo#T1tj7hXg>Sbg9Qt1d&E8)5xQvH6yTO*!94r`XnsW("
    b"GGpY;1K~fRsyG3N6XbL4Qg|vAw_*ZHxyOeTsL^7r#<0jwWMLGZ80#R~3E7S(`ju8mrC7xC{I<l(+tGnwb^b0Sr=kbGI=^Ta7<QVO"
    b"m<x(o!n3pyk-!}Oow38DxkZ-^JRqmANG}L68}45+%tHZC*^YcBJT|Jz{!F|yj(Xk6MEjJeTUCXa1NKNUT7^i2yE}0fm69ZpsNIWR"
    b"BUjFjEg2d7p2mOCY8neO(D=qN$D0{w5*WG0nu+7U6R~i`>C(W|#>RKy>$*@{LjJVGId%nmXnEoA0aI41&1MveK!O4_ZL&5%9!u!4"
    b"7AI)=0)2!(IscQ^?4`-)veg8x%0!6Ih$TqR4pgqCw|*joxHLP@?>S^uKOBoffW$!Nbs`i$DzxLQRsD=D3<yMr`TOfOdMtKY*LQfT"
    b"qKH@_0wKBpHukH!nb6jVuCjQZXyT?44?t34{~(+ze9x0^&9Fr0?fcPty;#dc971vk*5!)yx6&EG5z`x=q5V`RER_f^6`zc%LoJv<"
    b"?ulauR?J%cB8zge;VYHalHy-i6G;VjDW9C{?_!5ZkPOyKV@)yGBFMUHpgWwS>AjEm)mMIrx(z>%>qHD?iKhnZWD5S#MHpb=1XwX@"
    b"LgJr8jHZ~6fRAUSjTBnxSar=YU^bsaj?)S%mRTewv4i>9CZ60VhZ+MqIOc<m$als4p<m}RV*s1bR$6v|=D@|!SUPCM0G@_{Id5n^"
    b"i4+VNgyRE@G_>Pzcx@1KE~F1<ry^wbKewl2XzxF_`GWkjcmHY0Lv-HPGr&tNV}W3mWF`Z4KA@1I%hqo>7?ZJjR)FR(Qr37QqecrS"
    b"&gEqrKbQ1L2o236O0+to#{}%|D9?)+USV-eYs;xU9+RDJf{HSC_)q|OM|>@MUrXNCviJ4a`+DjfSuD}k$j;Ww>0&eY+J5boFXVk^"
    b"90V)HYVzSaflR;4<TNegk1^g1e~VT)togY36Z5gajkI;Aw|;9i6mo%iNs4Z(&}S;4?%2JLEy~}4s6vjL-&Wpejy=Z^3}+1seQLo!"
    b"D{F|kNThk#(MBMct~Ij8ud_;XEzie%Wuoha#<mmHAprWaVXLUs+i!qkjYpG!AOMWfqvcR`3k88Zi!TARlf4THTZY{~v$R3{#V-6k"
    b"lh>~Fzyf3`SuV)Y!@siJ*~XbD72QyFTwOf<xXg+apGy>nXLUvI*E@gIjn~{OQC%&N;Yx=pkvL}}WKOOpl6w6kpydFlE5w;{xWL=L"
    b"V6#C$xD{-FYRtxbRweXI;AfnYL=nZ+&|7l?8x#udIyZuLtF&?ejUUv#ln@reT>!2nGXz@oj|Qwx_%r5(Iv4Ae$SBQ#?chC?w%|5`"
    b"iySRpm5Sk=N-pZc86UtcHfFF4b<El$`tpknji17U2nvy9yx8{;MeL`F?wx*hQ)`lN=_JCC8?NCZkGMMM5VdbE4OF?bt4=NVu~UP^"
    b"{rkoOL56KRn<XG&`ON#2P*1`=Gv<}f3n?-iB$NCGv`YTMX9eWzi_$VZ15_iz#Lu5P`IQKvnkbOQD7(V$faEjx$MNIm7q=bI|5r0("
    b"iQIB#PK?<ZI^5%!lr@<VYZ8`%%)g<|fn;d~LI4a?S&EOw5z#?-h`wdwJFn(pOx!F6-XNHkACQian5pHjN8)sfoS^AZ%3UrDTPh@C"
    b"VDplTcz_(v9i%@B;0cAm%)p?`C5pZ-@T<(u!hF&XveIM01C8`p^iUf;`<tgVJxz-o*|!kIRa~(RG?;~eOj?gdMzuk!@5R`J^?_WR"
    b"MHghSl|MptRHI3#7TGRd`5p&|_*}s~nNRSzEz27rj127x^?n~|n->prLOy5o<|-R#^#;%EVx|>PgNu&Ub6POui$Qvo=>%K4A~{$r"
    b"F^Xbw>*K=}sHm90=Fvib2kr$PxF@lJ_PoiC#Tcyw-{UaLbeC&*O@?}K$-|ou_fc?78M9eZX@C}rN-$@kCr8Eo?oi&ELyVz<3FCr+"
    b"Y6h81!c*hhkC_*y6$@QDaIhsPH|>#QT0ujs-DL=}-YS`jc+Uq~p#nmCCPNK-5(w#DQUp00;L1a9!oT1{fFEOE=`_t`s38lA5ExdE"
    b"rJ{+-IK8h9KnPAsf~dr_<{62r3G}*IVX76Fmo!CqyUE(zjB)IUy+$R;cQ)STjBK!8qNCeMXw}-e4(%f{J741rCR%Isd%1S+HV4>W"
    b"IyqxV=>)MZ$e}BcuiW$T&_O90?Hn>Q1&>V8z*r?SBgU4A)BE6@BI85HG*CNF{BM>+e~vQ$TW4)9vH86JaqRKvNvRS%9|iGqt%C;d"
    b"*tiq;47K#0omzxbj{o>*WlqH4{n8~aRTR}xq29Ohcsg7!h3&5(|IUczy&*oUZS&dewr~uL3rb-A0Yw2}?_Qug>_4~&@)8abC%vPK"
    b"?E^ei4thZ&^9>|yllq?<PY8DI%HN3sHTn>;k#ev33$0D+7<d9DNoJMuRPs=I+(mKG{E8?TyMIU!GfI5@3j|0`L4k>8M<E{~oae=Q"
    b"YObxJKn8Eg(ypv5C;u!fr`M`&N*b<Uk+YR5?HPg+K?7j~Ntok}NFU|1UFC4sF+d-Xz*6E0<%q)ZYo^Mn=H4#Zk|AqIL9&>^5lTff"
    b"xQ8*PqR0mMI~ANvNjgctAHYv>Gg0-g($!DVjj|)UkbB;DoQOw66jT%b388edxO5Z2<>m`WQVA^(mV_U6YfEb`9q*56Qfx#YQLsd1"
    b"5{1g=^^~%cnILPMm`-D64DkU*LoZhrI+nW|UV_xkwIY4)nPqo^)j%8peI&iW-#@*VDXxwGpHjhr+(VrdN<pNYDBww@>frGchJEq+"
    b"8-mKO-@{kWP>R+3X8(m7zfa=<k!NVElrq36n0p^3ve<0E76)&_rvqg-H<xHHT;$}Ka@%UkC*I#!iGJerr@^2OqJCMTDu+!(<|HKy"
    b"bc8@jtfZTNH9`5F6Jcj1SG4x89vZHC6rnC9PimWQW+UrSo<;!|NRv{hifx!WX~0{paPLI!;Qbo-&`c^J`MkT{R6zTKs3HZoNYcSV"
    b"&LD-^U`oZP!o@)0U1dvN*_}nvid0T($Ki}N1OE^_PuD;>+2gS?+FVW<t|$i}L#d2(KLm<HaoeG8G9Dfr!%t>%5Cb3$BZV!~*Fh=;"
    b"!%Ai-RvXdrR?CyWIlSWU9HJeb7##6QT07l4Vk2&(r^-lw{nG=@`|AC^vDX;ujQ$~ieXI)Rpm@e>9VyIPJrRxyp7W!S7&@4F*Iwe-"
    b")$I<Q<Ch$cDpt-EB+Q|LR2z>hr=Z`JJl=?-n<6C^N*G{s>VblVXU2RmGC&Kp#_Kb!q8({TE=^CUf;U9U@na=ZE<U~0C~6goSfxOD"
    b"l#aE3ik|6VsgTxA0&RUu1}S2WMzg5a3I%LVJTG|9%i2GqG+9ydHT6sdD_;GI(rkWb{Zp^xiC6!`dwROFI%AwW@~W#iiliS8t$>d-"
    b"qQQ^0!Qp6AMqS8z$SCau``9a}jJo7KE$poRv*Ua1V;D%oQL#&7!6`rx8)iX#w93vh?EJR)p&){1?>IORCZEzS@(JLgAdwb90f93X"
    b"0WHG8j4f>5p9y1Pw$^O6%l+=P_5-wOoJ4bE8S9|S8GcwUV;y<5#MGq1;sw6}-AB-0AU149C_~0u#B~=o0OF~HLNj@fRAa{JJymdW"
    b"5{4B;drw7n!33~RQwS<_9Eq~A*l**;ib64Y%wPxTw;FDRd_KI=?D8UtD;T3zQ$d7b)!ppb<G&bWGg=vobzU297Q=O^${wi7$Y=(b"
    b"m;>fl3fNRAv{Z;#%*bcsmVggKBXwXSL@+cENenFe!1`%q-`B42NEOe9L8sbHZw1_BpxFpQ_trB`^>TQG96he@;M4-(J0LBEDHfwE"
    b"N1`Q{3lvVAW#kHeG-fe8@pUA9$8!SuM38<YYmC_t0?ov;NM*1zf`gby;iTV<;2QW*QC<vk4UZ8+Uuk3lF>5LgM4k^)WQc6{LVI=J"
    b"J^)Zb8?@CF<0vG`r3(2D@|iF}Zw8(q#2aB0ePJ>8kT-hNBp4B8MN2$BktcR;xfLi<jKWvX6gMt3L_ue2%-0XcUr8l61c543NV)Qy"
    b"9HM88^(a6o?^TE*2d|CbiuQN<GQ7OGfgSYZ!|6VD+yHExlyejvOrA)!tNR$-VB*`A>#FZ=0daVAN#!`2Qt-nWOw=Y1nijShX9yq)"
    b"IHc~}`QTRnE&%pk7u47P481O@uV3=(xOH=U_7i+NMst(X72Mr%AoO>Vx;jZk^)(3h^{4jU!XbNa&`P^|?_D`X_kA&HZ+17~NObsF"
    b"!tRxw?O$EB_b%+6TRjFc_}R^ly_a^(*;B-BDGqg4qdlzqQ@;y^s@r@7oZ@1L=nYrli)ByDEC#t{oIn|g16LXh%9+K~k+`!XEF*dd"
    b"IS~kPq7V`q%xguFP{2Oj54I<U?u1jFSSQGsc5ZoLvWuZlQJ5$^wty@&I$$e*-_s&VL4H(2p`_TC+P@0>x#VakIv6Fpgp$8F#74GN"
    b"@3m?lFmhw5B?B=5sU1TOiOok5Li4{FKP2++q@F*;T#GxHYjlGyYg1ZtjaY#}d%HnVHE;>P7-8Ldin4A!kwfk2*lQ86F)pQH)(iL-"
    b"$hhNEiuh7^d|LeEC35QiJodjX<^#W3+An%GGuF*Kp-EKp+h`WswWt5W5S7Dz&%UuOord)x9vt1Zme1!S_p|)A5K)m7v}B-qO#PF9"
    b"XQng+&{#@}X|0$iR;OUDc+5PoQ1sp~(tJibe$FlBi^62&>oW*Hpv+IT0UY{t6>^p>7GlSD8nzvkII;5%eg+zGPmp|IfpfmoD2s+u"
    b"NFAY!8(y{tj*pv;8Ad<@##0iXxCy-n_@p0f(^*rneg2G$;{za4`1Zf(Tlq{qR?*)2&Q;PNBKlsxs|MbmoS{J++Bt<U@OJP=1jgmv"
    b"HwZ^0=4Dthu$$pD8uyq35bHmTOA%RHT@zM_bX5X9jiFCk+$SYPLV5Cx!-CGk+&j3q17uk!#gS#c6h)SvS8*X-OqbKgky4||tMSY&"
    b"8d)N~S}TjTJ-whPo^aInu{^x+)n<FiZrRGE_{iYqAkhb`3l$G6q3je+QVL*zf|RSq#2~S_ABlSrh+!dSGzMM4Pd(UhsfCO+0lF&T"
    b"A`IFn_DFt&MOXHtcx2qbV)k%9?+-GCAV-M64vRUD=<~tG!3g29B$R|lI-g%B1Kc6TPFE7Ap0bv~j06XZHDarjB{+ZI1<r{q_0L_U"
    b"PGzZ=yGlhkz~Z~p*lj^27*f<+D?^0%#{i%<hN5TK?xO&590!OxOL#X)bW2`qr(!{fN`8L5r~ZC{u;06C=lZ=`{J7&<kzD<zn`w7C"
    b"(aS8zC>~>|z4RBiKo?I1MiP~jz6VBnkRF$!ChAl$6U1(`-NVB^oiqDb(0&en(`B@rMvziy$z}$kL*k6a(IAE%O3FBy76&`&XU~dP"
    b"_xqhq1eX6`XJKXG?;OW*3{ekW;wG=+!+X4|J%yD-^^24&naJQEDnDd852f<_c+Z};m!QsD*Ns+K*TT;);w9hZfe}s_PEAY!KIFk>"
    b"tX3A@mNzsot|8a#)YNdOY&6iPfu$LtMfZETR-<-xm1Aw1{kf^>XV_yo-I+N$QxY>g?N>4*yd~6o#zh#vKP$;o8q~;;3JQXp;(oj~"
    b"m%&_HY+dy^w;ke+MTs16T#2J#bq@w|!V~Uz?!!=661tBK<1FDF%kg3rJq&ak%FvfXKQ+wkkchV&QWhZ28Gx}_Ar=aifRRurX_y&4"
    b"ar)Vr9eTrpGP7L8aRn=+LxACjqYkxVcmalrPOXS>92Iwt#0M=f0%!vz{F9x4OM}E-sLMgDVJrJ*PUt>D#q=gFq%V4|n@G2zH(T`e"
    b"tOop>6lcz(sunV2PYuUduUD=EDyH&7+ST#S>~&O<S{LI=xg;=T;4+x+;uWzBZEX#|zruhGTxr(IPoH4`!^usSLpSNjuSlMBKO8-I"
    b"1y7Q6drmQpPg5cl2}iXpKvvP!%7{gUrEm&lZzdvBAV>JKqJt-ti<pr8u#d5$YKRe}!i*%ypCos1c@*9Z#fCAwgOBF5in$mAF%mM+"
    b"+bu-F-s}|@EwFjaW3U+^9pZhU_E==ER5lbEOwhqMa5;|KZGe7|xp@>B@NGD3YE%#+=LA1=>0u-;`O3p2wV)UsEk~z16nQVNK=9{D"
    b"31>zj&u#e@H&=|>M^TWX<AlS%43mw?Jhmfv-8bnvUDFvk^_Yy_Uh3?G4y5l?lWHUcCMMl1G+L+ZN$KAB$$3hFDQ5zkhldMs{|0{Q"
    b"?n91-oZ8eNr3ZD$h2)Iy-Wb`0fhApo#{I&W0L<@}cg&&&S0IibDchMy??j1A;W4^KQv?7pSh}NhZLU_ErINNm27)Q1@5|yZP(^vZ"
    b"Q@$(+k&9!`=Kd241!o0qZ{wBy1GFa-FM0IMlg}bd(STS36ZxN%_rY;z+vrpMOwp*`bomylk^&Hee6jJ6Xu-kJ=$#+A0>ZSv3pHM@"
    b"a<3@~g5M#2k4zO_u<=sVfviV%x*WzJgFAKvXHmM2@_52x4+(VF-#7`}bQ2`rc5m9(cZnV4Vg4C@uGH<d^!9cCu6N&{Ykay5y;Hku"
    b"T*fz{%+Yeljd%h>P?ikfliLU}<mes#FEQw-2^73q6~T8RI~Hjw!s_?Ui<W|M|42Os>JgFLjROIqYPjxjxv3_)_g7tOVXHBYNscHy"
    b"(mH7`TJ;Tvs&ZZdq0FRWa;pt&V>QynrS8@GO|93|yS<z9_Ek$s_ATF^e{x?&wk9t5sd{((XeQ=OcC)Eh6P=r8>q@`5zKXjEibORX"
    b"MK!1D$%$z<Yn?uP9^w_Uly)>43X%b-ooeFdx~1Q>8z1y;tEcx`ckN!Q=_7Btp6YYss-@Q&4ZOOl6$2QDe~CQs)!=nBD1&<fmLU4*"
    b"hJ@%o($($8H&z)R>Qo=xCLcL>f}0+8`!%|CzP3IP+?3`lg4G!`oAd<4)I+9{KZ|L|3p7`%p^WXlfcnR=^_dY>6ZNZ`#)npuvu@G~"
    b"#T_&#%yLS)z0@IeSW&AQ+g^0-9og%(*>FS&YjjyCF0DN^w3*HH@p5A5)6v}e)A{XV0_S1Nf)Xyioy~l1te%spNZlwQUMIv61@RD%"
    b"%Mhd^bFjfH?_7rC7scu*C4e?GvW&?B1So5WA%ZrhCFV301~uaas3PX%ecX79Syq*I_OMVHd>$l4w*W6N&bW<Nuq05QO3-G?_hXFd"
    b"-U|APr+EI_l0z$Ni)oekG=1A&R_Eq<7eyf`rV}naG?oTlmO!Ny?Te%8V=6(13q;*0!MRD~nBOYOai}WtSC=>F##+aHh#GiMc3k$g"
    b"^WE$zI7X<!s0Bgo`O`(Y#eHPIqoBJIcz5)#hH$fi#Sz)CZx4O(;ukIR@B2V&-gRKodWZ3=DB4fN#ga*4PFJm_mJ>(VIqkajvDMSg"
    b"uWJ3v6g1MOEdsL_t$ueZ$2r?^hT4B<<>Ko>etcTY7fvhV*A?^i$>7u&oRr4n)7P&{Wpi|rFP<EiPM`(n*~$J6e}QJOgz6(*q~^6("
    b"{$DyweAanPLlr3K48^sU-ZxnQwyp6Rr#J_#%8L_b=89m;Nlhs`L=>#7iG^u32p7EF<$5<A?f?EStz)dd13oS-%UpanRu-v`RNESC"
    b"03HDNqI>mNI?6&rbj9)zQ>9>9yWxi2le}Gx^fFFqh(XC{gPWOaQ)|G^j^>*7N7yI^D{GkjH&62m99aP<z1M(kyGgfK{DWvLalcHU"
    b"!MD^ZHq%<7X+JH*?*{(9GRJH2yVhi`o#<JUseE{Xg?dDz;z<FYeCX;eR1UpoT(#u@&oIT)7M7fgA7%W}@qWDcBaYTpimlO(p`;?="
    b"q**4dCVypU>{90cRWpqbtaSz!>}-U)2IbSn>nz2kshTmt9EEGq-Db%bRG#?=cC@l^#&gzUn1hWNz|eUo(@Aqi#^q$Ef@1MT4SR{f"
    b"yZ`}J@jVfRasE3f$FXv+@aYT+h~|j1zmUL}F^0npWmGGkb}oNVvP{jf+`CIe5||qxd!T?j1j)?+QzLLC8pW-jq}HSF0fB$!E~LyO"
    b"sPdTW$GbaaGXPC`SN0dWL9|*7CV!#F=sJe~`d{H(+PDP@w<-Ae3y_<G=Q_^i{Y9LGv2>=kyBCWp!FGrRgrn+VgIeG*Opq1x4hJ|v"
    b"8$--X5Z<Z5@G(YO6Y_iT0%v-P0j$y#=-mjHOf1ZaLAS=!T!_NK1Qp!vQB}MS8en{b5+)ZeDP6(c8oy{Q<+|Z1tdAL<=t<kkSbL?C"
    b"A|~zwI)TEk$i%E<%zBz)$h#OD1^y~PgfBspI8bLRMirLRp9u|De*E@E{D}55G2{?2xuKMJ(qbX0=B04pZroho?FQ6Gr=YL;t^U!c"
    b"DS-y^(FKBps%Y457HdjG7|8OBkNiR2cvh@pfP89-?x1ByBxmPSk&P*_>wY|y)Z&y|nCqb5_L0I4BCSqI6?b^BOsR;I+(Jgfm_gUW"
    b"(%+BTbg<JRMt~pEvCBvzx`sbq8<B8Cos}wLf#ABlvbkCI?BzL&&J#}W!l{@<m`ODP70Pt)qIf?$qmyN2Zo@S__9;VLO2GvqUsTR^"
    b"GuA-y2$%YwSWs?pueb1hj0cmU3@r<iT^JwkzU3p?m)gIQJSBLv$pKunxOlMcvnc%T8?6}0pC$BzcFIF;ar`-=_KPF!VxuRdi6)&k"
    b"xT49OcSnQpkASklYui{1G8XVZbUTqJ7OM0^?a4m0SDYa56^T`>?3$x2C!L(EggJokhNKzd%}Zv9oIO)(G7q9B*K=#e2vZ@x(KZWt"
    b"d!T3v7BQmA0qNeFp@~5xw&wkk)sHilYe~+$``A6r=Zm@a-N{Lzl)Jm^pO%hGxo)FVsGJl%ByeU}hEYhN{)^BfBr?pMqh41fKohqa"
    b"Ezxi$+ZWFU#^SsGSx}s#>zk_ni<Rhw6trWKTlso}LcZVrqCOxny^{JnTr@1zk(r*VhLa%~PlkoLzICsVk7w`_l6R#A#YLEeh{qdw"
    b"xr!cBz@r|KhRdZAkkS6}M@p3;4cA_djfIbw@oB{BjvJTKvK?}=Ijp8m698q+;W|dtaAgazi$qMhy$ZbcPiy23xO3|Z9cu*#5`iUe"
    b"h}6_UXbf*)Qf^4lu~Vy;kdTHzlC2zgZ4TY*B=9Ax%6rM>F_S+b78G~44XzM^!8d(SJ{5r%v5vw>aSffxM7?(XAw1IXuJMZ|nHLg("
    b"R?wRLZqZGj&vquzJ@YyEtH`(SY@BD#n;OjPdp9-tu*5Z>peG&T15^%bS6uocvv<rWow#OfMwX2Q0_~ZL30|W>i6`+U9a~$Y9f$n$"
    b"T-_ISA=q=igF3WauI#Nf7yFCamc%aeLp)OCK_@&Fh>=<qeh4&E<Z&p|ce4l-;T-Mf84pRfH99q+1jMrTzo5P2L$!<pnhcYM;DsR{"
    b"CWSJ3tqc8AuZ^cl*jk820!t5x5TzR_M#mXI@sUr(iEt16GYiZZ(Txr$3kO%*|JW+?#j9h{9SaEWX_m63H$_3}!&1Uc)jzp0lONoq"
    b"LK7N`F{0yNJ=-RE$`!X7<uKIluRmPhe7e?>B=8Jpwu2|JyRL2$pQMZEv=$g^Djs(p4dcDmKTTrFHts`!AU$3KF6E6(XSlKkW{~<s"
    b">3`6rxzf+#EWvmYC!<pAO5m^(XWj@yh)GaP%*Z?SNStwsYIV4&G~Z?Ah^F{QL}N5KQHZ{$6M?B0F9S~_nvyqr!O+n5(Yv|QVX3$K"
    b"u;uCf%Ubj16CGpH@pA3Dc6D>1-}LnE<>$m7LE-<Z(Ig|MEA#j7PV=Q=W@dfINTh91gA#N^1iUdv*DA5ak%e7KM9v;f{cc+mslR!m"
    b"KA7l9)NJCVZkRri&Gws>W3Tugxv7DU&(wj?9YAFf2C~V@SWd0sK3O^_Gr`;jE*Kajw8X1QKEU)CjIcl`2CB=TvA}B@U))Pk7iGy{"
    b"a_f__?|!qP38+&=sWkfA1#Yd4m8saFi;73u1k@3Pn28Tk>7yCg7DPW{dGpp7!@LOJ4`-YlpAa2mHwfb!KcqgZ{S@Qu4twh(KdD3n"
    b"xBIJmWtCWI{GhELBpxPqc}}IdQ;O1%;{K0*KGG+|FMb4!xd2`s4FW0@Z?zzt3M!R?;l1BKmZbXA<*BFRc#<V*aOrRc5|<OhL6gcY"
    b"qhgK=Ctp+9k%<nI$;5D3E}bUQ3C{5AyKr27LM`OC<@{NGdz|0ZPLy?`V>oN&z~lyKwt)vV)I~<{bC?t~PRyw+hB}Co6k!Y@A9s!}"
    b"l>DhC6ysXs0}OkN0)i*zV?^W(FS9}qee@v`H*4H4_+k=%c@1^nP-7eM+}(?L6BY&xN|}IWdz5i(bVUK-f-coUY$MCVTz7)m(Fx|r"
    b"HaRLp*irD_L;#R)?!tjSLH}cWHAiXLKoOizqDXVa(_>IrXR||15p1)O1_)<q>Cnv#FaP*CTZ3o^Pc}z#qdjA%3G$an$^v-taVizK"
    b"@LcT|#R}zTyxRVN*T?h!TMRYM2V@WS1PXI&<^Itqj$J5L0$T=_eKd8?oDyNf;3DoNvauyd){T0PW2S`@2U1x0PU9u!fzyT2R>YO5"
    b"#{rCq5NpE1Z<X{%0cj3iE3O;y7s~$X_)Lwe5Q*@`nbJoQhIFyV1)%#gU31T}U3W(<9v=tM^}j-CWFqhoqlpKO?|OVw-bRVZa&Mw_"
    b"WNP&JW=&VyY3=j0U?!9d9ajcyLh2=aAXpK>BvV2kmbZ8He)Ae8ZzNF4-OETWYgbvVy%sm~D$NZjFFSFywYaHQDC;(vxqy@0{npdg"
    b"Hnr!2#kbj(!pTVKO1c2vieJUne2~jDOeHcmWeY}LXgO%q9mObt0m!1W0eNs2V=~}G0)s-Wkk@>-p~XWY`U^9(*t^YlcFv@6Sl7`O"
    b"226#d&RR-D5&sMtXcJl+3lpzt!U^g%bDw%DiSNgVDyF$XA>PBn&%lEqNJi}5UDv;>9ewKU2gKj6049QeTf70sPnv}>4)!dm(iUaI"
    b"4zl|AluNOrqwQ%7^gn{JadgGpa^@I85;H;t#f3B9-Ul4-Uj<zHZ4g(Y$|n*1+CR03(C+_zR<&S-Qo_UKkj87tN2r3*xeY6lBdrfI"
    b"JP7BJ5@|IskkZ#sG5<y^btL?8_)6bRIH4-kddNH%s-ns)?%jY1+#g`*dPDd+r>QY+>t}L=?djtFTKXXB{j1u?)}DU+!dKAYBB-_z"
    b"bpnaN8t&bJGV`gI>oo=Q3m#j^&w<m)iH=wDen3jw#22jKN{NO$B<ta~okfL2NBm$lia|$EK2&Aq?8IDCbWuE!h1k<R3Ufu@?U2@g"
    b"{l5PhL+XA*y#>Cs&wrK>uwn!yxJdqag7XcEZ#GIwEbdAj>W!_ejt#{rmCGGCu3EF%)1hAcPy#etWSXUECt9N0R@lreb;p0(M5^>%"
    b"^_hcW@KVJY|5J0@Yt?{*L@a_d_WM)Q>#a}!9J4HY;ApXt14di^>CwgylsJ7<S{Ima7L<+fX`pm?|2Hq*KR=P;+$U;)AuRvYwDKuX"
    b")Wmv<oxk<}iTM-m`}wawJwo3yF7q<(-`#Z6%tGiUC+CfbAd<XtZlJMdZh)3GLmABUOBb<|94`k%GCw;QVR(S$A-b`BrJ^hlfoUPR"
    b"5m6Lle0eB)3UR<_*S97MV}|!YxmLTTxyBfag+(Dg{m<8Tm#w>YL#ws=WXsAq&x>J(9sfy+yKHvaB;{!$$Viy&girR+o|-GXNJaoF"
    b"ENy6N;`4}3r+ve*5?Srqv?w*SaO%-&%?7n4jvWT()IjGV^vhjoy}K*T0ks*#)khO_n^lfLam*Fy)z%N8ZaZrBQ@@$*7p)1q#Q-&P"
    b"H1d5n&82dY9*#}gjx*lPqI}MdQt{ea3`IEi-t!KDud0@4w)>5n>+4qIPK|P*LgN)k))6K!#JJ8eZPC8eW7Mt8#qe35{)jYJO{s~P"
    b"mpn1L^fQ0Rr{O>4a!bJP0`Hjvt#V@8x)C-;2Zrbpjegy_(J$Z+5Km~Vevn%?qMZH_syFn@FYzPr%3em6_2Vn-ofLs*Of;l}P<waZ"
    b"Khqx9Hs10&u-1+S>MrIfz!rH$;^RUw&7S{g3#SK#Y*bUlGi^CstaXl=!1fBS&+?d)cTO=h#ZwKV5S(XNr*mN!&JlDewLKpDlQmjT"
    b"wV63ylM(t%E(*C;aH~QGzagpFBf3=0G@Q*!&4Ls;;R2y|H+Quw{i=NpEB&8ZvLNm+h>kyWKja9QES`#st8(G#^}K!A?CTO1tRX>L"
    b"kp$%~C^b?MkwbyMaSjd2<e&Mb+kdFyJDE-sAE9^>rNt>FU6U^!PCS*x-mJxRV7B!~FT*Si(^rg1sfvvSUpq5j`-P$!dMD4v7t76B"
    b"oHz3VOM6#K;uWPs`O+J9)Is!$ZrL8`(<cs%);SPn_?$S42{KJ!Ot!5v@^td*G@s0o=#C#p^@M?c(pSkG>41Z!#8%?WMce^3r-VAL"
    b"Ltmo~{sDV<JVvxE90(}1I;yZSf;CKQhU31WJRZEaJKd{Rr*)0|IHDE?G3v|d^Uu_wp{&+3AFkJ?z%`!j%XlsAF`q3RpK0Cpb>^z|"
    b"v2~?2+ZSzEhuX(>vvs3=YTv<f?7K0x1bz;~mU7+8&oY>J$a@`yZu$22k2r^2Yf)cWqlxD)-00qCTqBR`hwPo!WZvQCn!yxnm=T*#"
    b"`{^-z*=j_V+R|FcGrBwJ1-8&$L7%w)QmpXAT61s|n$VxD^#TN=SL}(*5$*`LJ=Q)#S1>ZhrQ~RW!GREvrbE!dW}NF@UFGDglLP>4"
    b"j<)@~PO~reehp9~+=bCsd29kTtsg;T)9e8y`39-PSgw)EurExBU;rX!T7^y``Iye(yOyaLP8NWa0BwkjFAgP*V)6z|Y|R-L10lu+"
    b"{5%S)Jr99i_+*c6yW8TF0vKNiC<Q+66K1q-SMOfwt?OpBfbQuSikW?s9fsXL1LuWN42>Cue4#R*K#|o@U)fJ|JQz6oqlwpPpkX<M"
    b"U(#`P_@xeXxz?w;34|CahH!yLsvlhdnUFs9o2isHj}dPeq^ab>5qG;%fyaFXXo4d~CD@xd(hU!K8}aNp;@Q}u%Vpi8#D}DNTw0+2"
    b"^Qo^gK0zU!R1^wvS>nbNYC+jX<&t1xSxp9MkTTNRBYC;|1OIE%U6j`aEg8L+yU5jZm;Kzwey-UP{D82)A-lbcdS83AXKQ2P5B$ed"
    b"jzFd(>OHyMK;vnO_)k%`BXr?{S7fL!!Go~DaPgd^Ojg5`RN*jfkBHi%Q^_IzRXjc>b%XNfV2h!a;N?^{AZ|}0LqWu|k?DJu)<jwd"
    b"%GkH}8gJw_k|{3H@sK?NEKWcaj8#+@o6kYW^_i4(?;g{H^CX4W)_!$2uqZ-{I}>g-teghcbFh&JZ8nna_{Tc+#yZ_OR>5cv9qTk="
    b"tc>_fxYf9^y38%uNVtNE&EV9If?l}xlWbF>2otl45Qt>3y|m&~mkOQJ(5kYZC@X$B{~ANJN^-UNy1;B+g~D-!qgOOpdy2CpaFP)z"
    b"_mT;E#y|uNiJdo)=oNa*Qm*DvGPFX&Z1^Z<2cW$H<1?pDkTZHa1ipWC1T*{()P=0!++0sZU^MNeB5&`?cuJGn7IwVCTir84Num;T"
    b"D~o}5Sn$InsgD_88zScly!03_OGFWAR=NhMt*+gYR7Z!c)*w;ld@=&a1OK6f`1=^`6u3G3Z@La>o~B`aC4OkR*JGu%ib5%CH{pT&"
    b"B&NC$#_@JuAe-YfK4XPAai(72Lob7sSx*s{C6&ch9Ml9JswK`)H##m90`(qcr^!e67NcUm4A8<Wx9>;q77uzEY=irLq(h`*s>*#P"
    b"A5Hg0r*Pk{b`M$wpB;-k8oY8o7DWkS+$vx9?E^O~#d$Uawh%0*hU52N96ZxLAtYyiD!Qbb4-k5nGxQaI<0SYJ210>HwE$u&YD@LE"
    b"NT`GI{`U7&d-PR%JhYliO<zL;+S_5E=FUFVfgSNLq6hbv+t|CkP^hCl;$Lc8kAb#axb}((A|YXJv!E0m1_tK@v;(0BFdqruP^3hE"
    b"D9Q^<d!T<|niz9|$NDlY6+Ri-GkaCd`x#P$c0qJ8a;z<DNVx*(N!?nnc69|RD+!#a?@&f=RuSLO9HCO?<4SJutYCmXf<}RE7pp?E"
    b"TcHGh$}AxU3l|DsUG`fz-Y<>yg&yhTI6@X(7QVZVDjLilsMn}uvP_E$(HGF9pnaRxp5@T=ZCXnD-X?^KKrHQf#h$flJXyKL@KSls"
    b"L$F1fN6$O>79?PDmwCnl&sg9&NR<lFOa_X=;G2_?>ABrV(I6zAkS<B?MFAONpB(c*e*q;Vg<JyrC~TS0CdcG63S-ZBv%Ob3mkSK)"
    b"tKYLgn(17*2P%Yu@2OCPd<anDydiwt4#K7-F|6I$A{_jbVVFiBR(=em`w}W}*ko9uV*CSq561dyTH`P1E3W=1Dh>alb%0jU<qdQw"
    b"RL<rWCP8r`WdsMcFtjIhYW)vrQSiw28OF1HhIKWEb>YsAyP{ryO$Q$p@)6Gp3JF_3Oj-f>FOoC#;R+2&{Ndfl1-p=EEFF&t*}QUu"
    b"00y9mTe#?YUti(pU}4#Ku_X8Oz}@VEmdQ_wyQ9T}lL-ripB#w+V97YcH}_8KDnlzwJP~!D1B_>|!uy716bnFTW=SMT-`z_k{Y!-i"
    b"f>h$<U<GtjIHlY#)XGZ~I7NOD;*Ok%NK2L}gM7h%hU&5UNQW^}pk3zgCWBU$X!kAtI6Xukxal{w673OOFRb4N2Z=hm0QRQ`Ioz!1"
    b"fDu;EE3zdZXWXKKqcGeQKYkXEAHByTQ(abtVql}C#p59FoSH%F8v?|3xi|E>cTrcG5(i@JYa-7grESy~J4+UmyDQGUqq(VqhDywe"
    b"KVc%-i?U05iN`_7psqtN#R0rP&MreyAiHjaT`NN0+QwKU$e~>ooFbgH16DEbxfixctErIEe)S1X;q#GR;>`0f&=ME!Pvo45y8E*j"
    b"k$*IC*>~TUu=q#scNu>-Tkh}UsQN0B#JPwMZxL0zbL7NX0;XKQYj@h$7kcaVzJ{4*`+B?Cs$I3ew3<3llP+Z}PIvl;C)J6LSd7wr"
    b"X@W^f)`i&j!!OM>g-KuP=)#`wTEN+mhldpo3qA4(k&WzVSPxqBh=T<BbZum?=F;PtZBPR9NHHE*OaNkxBgp6VJpb7%#eJmQ-Do^m"
    b"Ey%3qn&LJ06jI7`DhrAiMW;Ge#2g!bxN<(ic8fpC;-X$|56wzs>;C2wXa3(2)FaM~^{KtGe%OmOeuaA6?~d}w$}k{_N<YSxX5$K`"
    b"*d#+z;!GWFM0paOsW@4BsQlxO^1`D9_sGQAgHK{g`((JN%5=WDv}eYO<7qF^Q9!RX?%E$)`qj;+sAIV0^x2_di)7D&l;e*)tu?L&"
    b"-Ir=Xm-%VptF7lFN0&*oWidehT9+wK;VBx3|M-c>Xx=?wq~bJ87YBnLOX#+NU3j6xQ5aZ1E_HF{HPV;E*>_zWZV7g!*eLhao^n>D"
    b"$Ofiy=d->R9z_d8H@^ChyXuP$bxb*+k4#@hCfT?XSiu~n@q`(!$7vCDA6vaPhF!OQYc=liar_amT(tscoL%rRu1^iPTW;daOKa>s"
    b"jqtOO^hoq2-I{h1BA`n-<qnc$44NomFP>H(P(GN1*E`Yn&a=_w7Dlw-%PN5lD@jOO-Nvof@Zt;F?Kc{FcxG^a(?sskE@pW83+ZvA"
    b"liBJ6XPJx0KWZ+AzbnOxBCRMigx<r2d<7-6UbEdy6ZC}>a%L_Zv;7UlzJ>V&L%Hamx0TR|R3MpX3%c<JUUbjm-E><VuAlZ&PI}2o"
    b"@jeXA&66eBnl_wTOL6|*G*Jmk;H?Hr_G}igwwnk(iX9eO-$9YYp=7n%Y!-@z<ue(Kfz4{?IMdp1?XDNMBW^L7AP3IKq_6MW4N|J`"
    b"?0@!TJac}K3<crJA=1B%evhw;sS3R2-N*fI?V3Hr`5E-;6|In8k^3C)mk~|4&zr4&`{G*1fr+_^ITjC|g%dePpZZc(d}nGDk53{C"
    b"*p!GY^3~8;#pSWuT1(}X3*;Q5zTJ&R|7Hz^C^wkd0|n?`Xz3WhKUZ3#*T{)07u+jsJZ-|@OB*r{Py;%MXrs-1skCEkfN&RU={bTk"
    b"2n5pyf^jX5=svbKD3gR}RFD*uu*aTeLP$jIicYYBlOX}>xNK=4Gz3*(#DZ)sCrV0u#RJ|%x7P0`IL8&fX6IP(uGK9!T7~1pK1q<6"
    b"3lb#x#{h!dizT2{0}s~G2`6-U4GqAH2a{BGP;c&XqZ^54&stIISarq;F$2?owGGJK=<`Y^{ZlA2vj$nFG66<*YHqnuP_2{1%JKSK"
    b"dMD9xGcjbF06giKeCwjuzWb~<E?XFrM0+9#`TceSB#p);paOTuU`BTD#u1od_u>zpIo=}V{G~Mpr^>)Y8}>Xo4H%k^Gqwi8aM#1m"
    b"I~HVadjCBQ(Kjh54iLavL-%BfTcOE7PA>Ann0m6nV15Rv-4w_cQ6^)w^!oml%N#^Kn}xhd&oh!xQUC_ePpTqOSKNViOcyRU)&{T;"
    b"rf0}-b4*GiG1bZ(V{~4`HAgPXR<8X*P9eV^33SN38E*L_?>F*xKcIZ=xojijuNpK_p`8xXrKa4@-bDot#|$1XxFHAn;R^VXsU(M^"
    b"(`dR7Bc{iHm53u$eyT5#*GWCVL(>&YK`8%F*t^?7R3=k*?}*43rX<@{w>-?Z>*47Yp5@{(h&YC3tnt%~dL_J^Wp}qdaF*TjN4xl?"
    b"Y@JChHjE|)nJ9N~O~xfAS{<D+sp1(EXZ}Z7Rl^M`cy%oXr-f-u0v^V?w=KtE9WRuli(iy%DFomHb#}&G3RI!(XlAX~Gj+3x8L5PE"
    b"Ba<ZfE`OD`m>sM)@-<Mdm|0E42)Qvg=eX>Ywa;oomBRnyP#HX?ak*ED&7qoLc>?c$l5bWci|)#V&3?~T!EFTh2uUhcKkZ45x#Kb<"
    b"v29jE8!6u9hkIsK**{~hl#*+=>R-xf&84rZpWNamfwP8H6S%xNLm2MXNWZ8nc{#%lx{@kxFBA%!xfm%7iex+`YcA)G<a;rE>P&s("
    b"B#D^eOUg@1#wo|_u_s`Lub{|K#1E?Tl;bzUDeo}X4#ikYm*NYG4icNx+Sc$;0aKLGaiq^gujCdUk1?eODrNT^lr$5Lz!X*_v)UxZ"
    b"y$=&I7#eF3U)#k-nmvut(3zG}ZTIRbrP1Y78j8uZEpv;tAu3NZ^!OSPYywi5fy&STU)G$m2;sd*GL*=jUcY+u{;qbR-`9F~s*;p1"
    b"<`2+hHZZrzlo~GKz9N#vGZpCF38h<uUE%dfo-V*G<@p@<6$r47DYEUn!c^W=HKIkbkwrMf!n+xsqes75#lNC+pC}hwco&yXSaoK`"
    b"JA?t^<A@Rw)qg=ZZ8uhi+*QTR2hZmEOxVFGY$C%ego4*Nw9ugdoM2E5cH~Ao%WOx1Bu7x+rYv7{f*%UlqnF;r7{0el%ND^D;dc~B"
    b"r<>?=9+i*?xL7K-f*YX{fp(GcJ`N<ZU2#*hA*FLq05ea7uiThZPD%Avl^~IF{Xnk6q<S#dZVE3rH*=1c16-V9AZL)Nb7hKenFvg2"
    b"$z^VVgyXn4F)%?o@4w+oVJRmVg+~~{Kq}N%oPf8SwAUuiV)M2q-7@L?_IT*C{3S#J^WD`&8K_<iRF_$FcU6~VpnBPe5ASl*o&O`5"
    b"Ph*<g)LDL8Ir$^)Pkat<@_rb2I(C8}iXa3r7a&GKP(TQVMw)*W@mHbrN7|os9o~#R!U@JN6o)zmHhI+MCawdhiVdCOZbUpb&2N??"
    b"R+IYz;d~!oYBsj?@*xD?AP6smnmd5yjACKxH-l^H+uE2Q4|eRC>Er8xa=gdsxW{>|dr`l^;vDm}Bnv@g2vNZ0Do`DzOs{6Z;)!8="
    b"-e%^*hCjuoNapCXd(m3&wr}zpWl-ts*XR&%q9sL8=FEOdrRiO-k8h3xiMcc-I31X|1sn2e1C0C$gcQn0gNbfTN2G<Il@CJyWMTWF"
    b"C*7pU9xq0Jv$t<gqH=;We@!M}kQo?c#%rGzZXsXJrz0}S1T#}|2GJ^cp+@(9oC<T(tju1@NR??zU&KO4dKB5`xTv^n6JLo52|?}6"
    b"Cbz@0=v|r+&KMW7`Goxo)E&*uB@k{|fdMn6;gw*xhYCo(o2o00*mQ%pyHP$DEa^A%jAC*>2t6wz2;0B6<3BsM_cBuE7-QKlKvd<Y"
    b"|Eg*y<-9g`I7=J=fO}^K<78KO_Z^vVqNk8sPhfUMn4?iXO%R0qLj4yL@FFB!yY~`!w_K7g>$`&M7p>;{Kbmx1wvd_7!1P9wHxDnZ"
    b"rAbjAoZFJbVUVh%O(d|1l6b(kHivpwFS=h~wm#hpevOSo_gG#wB6K~-AU&~-)8mHPP@|=zaqq$;(jxFI6#0hxU?=&n5ph`V>Ea;)"
    b"S#82ZL>v*%1D;E{A(SEn3+;=b%CJh3^0{#M`F_@o3=4t~VuD^BU${`Lfl`T!&wH`;!b{Z)ugACv@(<+8{Kn>L6-eUo3(J8rP!`9J"
    b"S{TTB-NyBue%@|f;q{xBec_%d@_~rcu56f5`=`hCL5dk5`z@x_5c%Cr7QRNiJE>)gU;QUSp3`=aG+w>>4r-(?t`ik+4kQ!X0;;!}"
    b"wVeri_n>Jxi6X8WF`Ek9%Ijqo^+vBakh`5LmULJs&p%8*thy54vcn-My1z)*ra&7ZzTmBJT`UaG+nqDfxs|KMvR*hj)hor<X%15I"
    b"-?|7Gx!@~QO?i%e4Fcl@{3%t++u}*tr9BbYY^*7cSVZ$FVbS=Z&}iVAqYauKWKz(P#`K;6$wi|$N;bMKP#2|iC}@~KpQbn7%3E`~"
    b"VVprW%!u$}yxYTe@OXd}SzJ!&5VaEW&fr<{gRBCTse#CdCst+5L4oOA<Z<G}!Vu|y9ly>ND#s_<<&U&RnT?C(EZ_~$1{K_fyu!z?"
    b"Umru^tk$I5D3gulOi_@U%Ur6);+bLdg{>=hmIPeO$g?akdBIT6z-#wt2Ig2ekfk+mzV|wlQNTDRsYQu{Z+28J?2=?4QX2~INH4c$"
    b"Dg-@~S5$l|U8^QiQ^2><KFF?3HV)5B=v-Sr*-S6EtK#qJ$~0wjl*U=?4uo%Zyh*6)Gz<kt(!|@s>?Mv*`(%B$&NOCng3#XpX;zDs"
    b"<rZ(Y0!@a#Dy=XLS4+h_79n#<6^gvkKK82>O@t$^?PYFYuh+n{3nyt&M=Js~xh)~YI)&#Ni;0UhKT5F7vsVV7i^yr|M);AVZzUBf"
    b"fURu3R$!bFt>DLvv49mIVk}ChCxrB3Sq4=U%Mo4B{IN$rg$f*>xDjs@!k|RJVS&GE&*Jy4JbGbC!SCu^tfazQwd+jAX6wXRL~0(_"
    b"t*m{m-}P#ZmU<fnvXdx}sKBaAoCO}lc^AglfDOBRs0U-XYO;)RtQGtl>EaM)MJSh!@Ogwr_PQ<txu=1ABVB@}vzzJ|C%nXh@<goH"
    b"T%eK1U5)H=og=qF;R{A0me_pk)gi84{*!fCaHkI#R^;f`aDJYUT&<+?2@991vJ{!_ThXO5!81GGUB0mm1se+)WhE>jOK1c@VQXo|"
    b"mu_fkIKom2C4;CD98qK?O$Kf3FVPVm`A*a;c0P!PAr;~Tq9-?^OR=rLlj3JgNHm(5bkNj*Y1*?<*l8l9>WkYzlb&NlIrXaIz841p"
    b"@|e2viWNRSq;@a+3=RPM#=~>0O(J;ka!`0l@BWOd2kc<xdN>saWT8Cw$-H_*4qtm8OGS#QqB#h<h7{AmttB?llYKt8;T*N&7bSku"
    b"x8&Y+E8($wXUY_yB-8IpTnNOg9TFZW#IpBM@6|eoItZwxkK`|O4hUjG2>#;eN=#93a(HIwZ#gyew<^c<>FDxNIlCmc%r?ktGmXS}"
    b"%wouCf!L>!lt*NKD-ogNq<j{>WK#Gi9xz@iS<XiWHzcL+;z8{gR5Tc~x?Vj;_)Pdhfzal900IMfQny2MxmJiKhBeOTmaU^6VM-&M"
    b"xP6lk@DKDVa4$co(&btSpEnaOJYj33XEAMvp;Z$h=Lilptn!c}>v{+3bxyr4Gb6*do1S;3o`?{@Xmy48{a;5+5Gm<DJ;Z>&fN%|J"
    b")7Ye6U&wzTI9C7Ff%54uGB?;=yVL5OQ3!b9gd+Pus30d~<?ww?xA$aRpEh}mk8BNZGGV{nm?d%KTUc1`NJE(}>ARnq4TgM`c);lh"
    b"?^AIZTShdJ%H_&I`5=;6M`bplvrG5HQ1DZd1O51;GybXyAf->ni%o)k`$#`(dGk(3Es}4S7|+WR?4Q!N>+M@_%ghu)eTb{i(9DeZ"
    b"<u2*AOH9KU?(`S`Wz-vVmYdn=)?PSaW1T(LOanFr#CtYWUvv<<Qyo8><%kR(GImjsByfyr-#(OPZWX>D9zW{zQx0RimPRxmVT6<R"
    b"S*nqNNzA~`_bb+sUB=hlv%smzL|R$IyO@{v39j*9B_t%q@Z&N(7J%(*&RhDmkD#z!d)EsRe*;zSI_M-6z3zQp?7wK<)m`Kl!+G(@"
    b"&mweTS7?<}u&#ls!f?Hs(fUftgCqYLY%0w!ipmRT6x;*x_6|&ovX5n8p`)lvV**?O%Y|41&3iy%rS%r(w!F}BY%xn*0KI3KE6As1"
    b"@a`Q8urK#4Zu~rw!$y*Nc=s+ZR|`om9`My_o;TLRm)%SC#wGcop?d2LI*++FL9REL$4uggs^O8{Q6jYN;@jB0?%Xzie&ylkkkyCx"
    b"k3L3e)Zve}`tXoGc(Z5tQqL&yB69hmGnj_XU~-Y+fox956UvUu6p&d@SN3Ky)kc;vS=gAjJ0Q{$W&<8(`<7Egouf)<yREv*Dx!SU"
    b"#*1~TQHwOVU?ghtbX6B{w|29d$LJ_8{%MMqPiGCQa2{%JP?dXL6iJK7kB}=x>MiC(I}7_*xVOvfA$_cqS#J|ArAJhVnsXI95qEgT"
    b"V&|m%_ATttfFkK|ep1fR9g26qVfZsF{w1uX1ArFP<v|{yHtd2PKduyU({G-kZy|XPa>PoSeJX%Y<+EA%yCnA!VagzRE+{LO4^^Lv"
    b"WhlBk&OkI5L^&3FOR!?&@XK2Q@bG}Ch-4JMP(BC76}t<f3mIY~Lw-8sP4<S-gHEl`7_Vh7a4w8^q4tHZZjHYL0ypDtp1GU%l=y3|"
    b"{0^fJh>dSw-K~bC(aNiDsZ`9e@--26@42s_BtfW<!9Ej;i6({seYgmbAzlBH-<F1)x@0^KPb<6~#fu48CBrRHvY@b>ApK1fo*@q1"
    b"9$n8@`D3O2VDHvM#I;B3^@@^kOagZ}x^Nvta6&AZm}_iMTD#!u9t0|C28{gIvZ7-6?Q&6aNIcy=ddW0Z!6O2^uuX2qygQ-#WOxL4"
    b"JzLygqe|~qPG$&6ZoYWPq6xaoCJP|hmh$=Z3H-^Y9;hu$Bba&_asQRul)5GoM?6RuN0E{fes(R1s9B0K8!9(tu*V(xwfk<Z4}_(J"
    b"VBe!Q!H{4<{5$MH?k85JV~aEycH=sbRaTGsrc`7mx6jQ}v9{c)*SX)<`>ne}ttx#re&Nh__p!AYQH%oYl11ruPDee?8>InRs+7$Z"
    b"%F5QE`Epmhp>0N7)0@X_0ALR8vBiV;*dnNK`wT9{7=sIzd<To}_~$7xI@n_$Iqqkh;y&}RGY(xLD`0-Bl|&Y*csr~(gHUZXKfy?2"
    b"Zvz$G?-DTBL)B5DWZXc7iSveC2-#DF97iaNBWO>11dK@8ZqM~_O3FsQfH%bZBZ~bb?+=7?941*{jSQ~};HIE0kixF?90AwQa@a#y"
    b"pO1?Ff6W9z^JOo39W&MAeKLo##cumXFPupiR+)^7j%V2=H>o&HxoY5GvtFZ@6J}u!GB;}H0An+hD~HTZdm^rBBq81fV<@<g%QSIH"
    b"R*Y!7F$PiOOJwr?XXsS=r)dp6#HB;<{&NPGSPn3G1gF1!-MzmHSRG?#J8aPQG08Za7gI(4O!_vC`QmMvX@zE#19_5^&kpB`-0U$x"
    b"cm_Kn-HA+A-Y{{P2NH+*r-&mQw-wD4y&?xQL?4TT`Wg1q7b<*!xq0nJsq;T6HoBW$aCARCv+g(!pk^3en3Vq#%Tzw`+|wg;Bti@?"
    b"!5em6Hg~7Du3C+|9%jopl*gT`A+MM>0v3f$(Ww*`D?(H;eX<(mUTb`C)MSu<?f9G;Lf;5+V_$3%GEZZYnXcRiX;uAIZeH?xs6=@;"
    b"!AqIFol5(CV^ZmavdPQat-L2Ow?Mg&{3Aie<^V*|8Ks2}V7hRe^6n2)O8ybinc%Bu?omyUTZ6){Mz4qwgo0k;vT?D4S16ktdwXGW"
    b"uh1*<yx#B7rR1U$75NYgFedy%&y@2ueiYFR5f@fd3X5my#A>rxU_Ns7rFa(QqQ?5Nue5lUPLS9tQmO??z>}z%v5G?+3?opzj8sjy"
    b"<{m!zt}Bg~cM_=A?`X>z9oi5jw~-<N-zEmF{p0)DW7bXTkRsaro_<8?R6-De@aIl4^+(jOku}1w)vS6L|3$xXHKADzpo2brOA5=-"
    b"1AT|*1W!0cf2sAvBT+LUxg;!#W)nSr8aJIz?Yb!$CFd@U0G%xC8)F4aVw*TqQfv5Z@_-&(SILCo3@s}GRAw&m(u72mpC@`=2uR5@"
    b"#zSos<M7-OC8JRs6n&{Sl$giZyYiOkVjJ+%^!lf3-$1XmS8F<}JSl62qj91v{{2Enql@0Sto8KX4ZBf6DcEbN$G_FwPyJ}}W&V0%"
    b"e5#KZr@7-wH&@KPKC0Dg<#G4)C^vtqwVKmPZt+xZT|UvX8~j&3t78+BO1D0#)w(&X-#pIca<%4me*69XyjyGLo{s0QAHOV`xze}J"
    b"kIwdW^J&<<xGaC}UVNE<`SxQ{xvV{Pnw1~jN^}0Dc>Qf$yw1%(+Lhy@Vdc~Edu?*lEax7-O`wNH^V{iBcT#R#G`B|=_307z`(;v}"
    b"f5HDIwZX-9eOi3I&Y7L3^5EjB{P{<@HeMVb(NMdU&t2$u{O##8!2DU(=eFQC6uGGVIBMcpYPF}&-Q!7z>YW0BjIH+<gWMPE7QQue"
    b"xl*}uQRDHCA7RYur&+6Yn)R~T6u&RF&Y)Iz2Hj&PH{Uw7X0zP9{8k&o`|bSm(?#b8G*vJDxZW0T0B+d`0(H?O;GQm^qYi#00PFK^"
    b"w^I2sp<+)t_yfR8F!|GcqJKIPhFSv~;r}mx%wMlhZ?=o48rB6^p)O3qMXlWIY|FLFZ=Ggy()n>Ysa;Nf9R0X>f@!Lke?ZYAm@It%"
    b"qx-G)xjDi1p}`-W9KMITKd3&uy8J=)sec7N`dyzqeeTeB7*2wfes^emh`&1bZ+4nyX?=Pzt~H@gYV)bq-Oj%(;Ljs`y%<2lb)+?z"
    b"bEE{A^zN}`Tu$xJkL6nBqHdcPQ!6*A9er_NE-yY;YCwt9R_Cc^()epnCc!Vh-h7!4E~n0y&F5Nf{>1`fnN(^`Ag{quZgYB3>kKY_"
    b"0I3~2pKCW4KVWvhI5)NC6O^k!%}TAlEtfhx{^R)<XAE!=e(Kw&GT~=J9j#&9IV^|&0nM4>JG8&at%01O{q6jzOnpr1Wuz&3-#wmp"
    b"rdDSQ<1>kP>k|_un9zCw$h)LRpD!+nmZ^<aw^9pyKI2@BoNc8^<(fmlUIhqjg7f=?aMtkskIooSg!BIdI5Ua1pmF#!Xnrg6Jb%Xe"
    b"xC)B{sy`u`sx@7l!jv`{r*rw98m$pd9i0Crjhz<jCGiUAA8>jJ^Sp-lF#It*9Zk6ZFN?ttiyqas<)=%c_0QMPCakI3+U0=pi1bEn"
    b"5q&wi$J0++tlxq8y1+HpWccZQv+||c_)H7A{`AzjL9zm}g`pC^sKJ70)`qw+Bmzq??wm8Y7&Irq6zY{5;E!YcuJF%sz4<BkST5hx"
    b"YPUC+KluHn)ta{ZEyShS{ZYwv3D=d|57Vc+ZVi}HKW{eb<u*LLg>ut2^Q1<5`UGnW7}0dn?$&CE0OLci{Jx9q5sH48e*g5Imip(}"
    b"b-&!g`FlToYSo{RX_f1>UO7kvU*3QCecY&5+5q&V{h=|jZ*jf0>#f@|47s+rs7+ek3G`KO*}uQ9w7d5ATC)LAt)6?(f!VILbM+?F"
    b"ueDo^I#jH+Yb_d|Ifbbhx2c;JuCGb$w$<pCVf-)>&~+y8u2q|q`^|4h4IF=K+RA-L*TQY>w$VKL(7IJ1txvvRC_k|}z*pvG@H4q>"
    b"d#@$myKTV#-AVfhD%@VwZY!d$jpGvUza!3p)(|9q4`{f6-}t^&zwLLYNFTW0-4fAtp`Ch@hz`g5`v*x9^$LA!A#61p`mMF0t<MNU"
    b"4g0g&7S0v?!M>2zTkq?)ojSB#1Dry)AMibn3I0W-VEc$I6YJL-xA&I-OP8v*kGTKa`}1b`9ww_*`_^tC)wid&SP$Rd0MPfXZ)GG("
    b"eAaJUZA1mMS?<HSzePA2SQp`&z*sDs;BPdMkK_2;_ZQF!))#O=|1?^}g>_z=<ZIuMt|sl9$x{R0x4ADUUSmqfse$>2Cr9uH+ovw5"
    b"ok_d(p-%G$c;xnh6z|3O8bIf;chrFYmaX@M$XjUqwtdd+UkI3hzG}DU^)}5_cXBJ|>WJE5_*(QG7B#fdXSizL&!>RD`fUs7>mHtA"
    b"#ab8U3H}rK1^napCe^Pgn{5BR_;S&>{akC@d~eln2>wf$s>{hFH$~79!&gXFLj)M+=%{x2T${jN3&Vk>U<`Y$yXUJ~{pLFscn_eq"
    b"o_}Aj-&YX6yY>5<&+GS{TUvh~`X7<~w4OhG1LzmPN;<G+dX2$%pr7aa=`G<7mm<y!f_C@b=uF?Av@R$0{QR<6X?1}Yw5;#T%kq5-"
    b"=J)dAgY~&_m2YGFOW*~716*p7{s0}{%k$;15BR%$f7N%EPq=>XO~CIZpz5Z5*V?peFn-`qEyOBJb#vNT1OI?dYwv&WeShD*b=t^("
    b"+P!kSUN6^Lca7Wm)ew+g`*!{w$pXJdeX4(Zk$T~iW-%|3BI{-cCuJemM@qe^7lz}Qt2O!Q_zI-(aJHB)S3uFGL(0mwqG1P5D|<1)"
    b"@)Ho}F(Gx&%&ahs6CM3$=IoiyKS&X$gH6hEVaUsSS0)q^_Yp5JW)VGJvBKp|{|*{cLvpk3eaG0&WcIwAx-q!W0N-znb;;!EzmDex"
    b"g?Gz<UB&RRT+Y)N2qNq-BIrc9Cl%hMmGo;V8A%GygEo|qDF+&-N6VEtw(!hukm#QL=b}{1V<6^#E{ey;|G7x09Yc*QWi@m#Q(KZN"
    b"stt!M-=7HoGDeody9S%_7%wrjS93$gw76I4dP!@buLqoG*@-xS5nftcf$xDW=3fE4uS$Oo4#jVKIL72<h&s<$MK88kD6KtHq)b)g"
    b"!@DFF$9szksh6cxI`|Y1^toAko7QZ)#zek6PQ5%$y{fzt?Yhq^;yHChby4-lJF+~(lzRCEB@#7<X%3uXuiCVPpZrcz>14ruLe3`<"
    b"uCx@$L`?t;bRpJDEyCdpP07|`<F^RYCAzRk<_izTLNN6W^#h9zi459*RVq@V(BZ4X2^}Y6^>BAnbu!5Jh}sByNo@0oTmi+AmMm1*"
    b"ayJyGv?&+YcxQI_s;%d|fJ<N=OFf55QMfwvgF(8*;&J*kPX@xIM=zACPN48*fjj5o{3kl{c&G$0S7KaB$lIRt)VMtFVK{wNIZB>p"
    b"hR>;J&k<^UyT5h(*qGjl?<Ym0J+!(dTYdCtDt<VenXrN`a|<!vLLP>iE)*&$H%AjP!~vd$qu0S?g=uzUTP0hUf)SdK9dP6485h@c"
    b"{%H8j^LO+;JbUT~z<tI@?L2bJXNn33267fn;E@0-NZlR)Abz$;{96EW%cOYpJxquZfNr-E&@DMjl<+2ng8;=3Y$$li+^gjCGc3CN"
    b"(Kf;@JyeHS>jP9hgFi>5uWo*E_ZD8cf$+w0B&wh-i*{H}Y+()X?r!f2;2y}tnUC5l-ZVL*{40*kBPx->#VOb&VFw<qj3?*CFY?Ak"
    b"*J4R`k=eA9hO&tI@_{aG%rivC$JrMY6o^?JrzR$yaMYwm4g+D3?{LPkMkeg(7P*<s&BZ2_<+P}{dvK5WY_TL{hSg?)7U(n0yTr-8"
    b"2BGu%1EyJ7TLeBlTiTfGf$y_u+I-a-;t>FM53WUyQBF8&uUxETFyz{wB!kA1eF5F*9}BPbR;S)-Hd{@-uGj~Y?sWgHMT#?tymzG7"
    b"{2PCJDLVf4Z)^Gj<?QoEd^31z&~K$1kfHHa?K^31Mty3xE+)3osM|LelP9A!wQnz`pN;dnZCp$zXh9nOhU#z&H0bM|`5SgsuZ%jg"
    b"6VNQ)-&}5wzI^+b8`j#-wM%t0_10zib!m~?R8Vc|wQkSP>(1?YyLLZ0`7~@Uow0NB$!sof$7}f4x~<*JdPn(f?bGX8zGi&<{qu(!"
    b"lq=Oi0d1e0E>15#&el)nu=Z)TP`deE9$x;ach0w8+TX6aV`pq^mtUSbi|J8m`K5fb*d7&Lf9zdeweQEDpYrF6anJm`ef{mSg}<N9"
    b"&nI@1%1yD{m&-1JR2i?^CllXj+S992Yu%`W7Wgz7jlT7+&tH#^8k3vZ0>HdH1!$YYdGr0#edoS+Vb%Lrjk?pnJHETGeX#F3TL7tE"
    b"dm7%BKV8jD7;XK1>k{a$ch{;b-AwG-d2iU-lm^4)M`-eQ8~?rR&WGQ7AQle>AMZauO)oFMmq(Yi;~${ZerinGqMWg~`dpcu*K0S6"
    b"-qZHm>zn)5<mB^Zvv+g(`tkKz>E_#0>Ct)p+sE3sAt*nsyZY1k37WF%<N0;%WO&(p-<|hv8+XV3``X72%+=Gdb0_}2Y;Df1^5SxO"
    b"KO8<63m+#o==K-gR{i#=-s)d<ly2%ydH!tu-t5@7%a5O~Z|aljw`Q%=&JTZYzR!0$pG)In<Dy%5eQN>YI@cTf_Q(Ir-n%s`i?oS?"
    b"_x&r@^i5T5zg>djsVDj(lQRkk0ty{FDijqIJgnsbbpQEzo<v=^s=n@?h?$F-D5L6iB_z-Jm?TJh5iy1J-chYnUPRkl;;2n`ectwF"
    b"`yI5mZq!QFLENpOxlxO^2pJTvqKRRDm+q{4UXX5@?97ueYZ0jjnLlad?w4wwoK|5E98*hf&dpG>ES3zx9A)9{mUD)xA6KHAN)oxP"
    b"B=I(!)zC<?wI#if$fk+ZnsO0BJ&}&Y@D$yJT+>YB9IOozX5PdlK?=IG+)`16mOX21=Bm4hT{>zthXLq}njmvd<;0O~oQhiwO`+_q"
    b"Aqvdj+dzdZ_U78x!MWsjTkRyGWSpE)*dEV7aA}z&l3qAg;_G*=<%{IDmL=87gaQOLZzY3eLoyu4BL3=57qlJ)Iw8MJN6<M7E6x#z"
    b"ihVlFZ*-xKPtK({aszXvN=D*Xezw}U9YX<~?3|GyI+?ZYH)1kA#EtS`XvQJjqzhXO3NpV*U$SyClo}e#-5>RAbpsG^sU2;5pOeec"
    b"Q3$6pLHL>>3z_2)Ulu`NpJ~xH%)|5;lx;P+tuzt*rYuga^s5_u9p}fOHEwhqx?Natog3ek)e_WtQYRZnSG4iLFA4fj5I0iz_F|5?"
    b"<~djfHvyu9b31m+R6F^hw`|7atXQ?1yYX?5jF!>i0R9!K+-N@A%eGiUlXgsvh@gYSx5zD0q>-%*5@V};g(SJn6iKz!f#Yn4#23%O"
    b"ia!`IUzW<N5bQBfC6?Np%Hzl_t@fZ8Y$XVrg1=<nH8h+*=Yy8%@x{c$b(&z&z;AiISmC!GRo{-cSVCA`$olP`OLmY`e;K#kZKU50"
    b"3Q47<WvX5p1}>QlUs9>Zw3>i&KfcpzDC#%RjUIq8@9uo;i%oax4VwP=5Xx~8p{oweBElu>Brf5)H1U<q*D&zRDUxK!MXV6_Zq(3d"
    b"vTbadv!*C#%fy))pk|or(+ux69QSEfKpsi&#&h082LF)n3IoMZ`L1wMfTRq<=WaAu_w|X}qBPvqb&~*tS+O8wH<rpmL>H5&Bl|bU"
    b"+!LT|(*h00zNGhk3@|(qO%fHNLYrzc@z<sMyiS5}=@7{UvgE>4NU*INv|?uH{X`7U=ceFm<zjty@1`<vhD-Nu1p~*}c80(aMrI<D"
    b")L94Da!)mR>h>DJK7sJ+AKFq37F+1US&~U$4tF{XeD{ZL_OfCY?w#ID8=M?d6`AF@7JQrKjX|!-M?Wqmd4K{XzSh)lq6=JY5{GOJ"
    b"Dw9YcBGJtZ(ywI5GFYfcp;oBpo5G=cTp$ba&eRcQJ-ny=B?-AZgb-7uR{_lc1cABURA^DnHwSBlNLElf;yqu3KwDFusLf*E?4<HE"
    b"&)ZXfQ%3`!IIvf$&lZ_5Rr;x^q|1|9Tn0{Gy0sO^@hBK+$>-5@rX-+dxroT}Xe;hI@n{$<^<vCXbaCl(;((z+ZJ@Ya+pfp7hCtnk"
    b"Oj%AZ##-J~J$fP{Ox<o*>x)^eXXJvexYA~e&sj1E_gGHo<$l&Xj8(T#j?v8w`9@bNPcfatb&%yR$zc9g3$RNTc*(RZC|(k<OU{o="
    b"EOyBQ^q9@-RP!cmUK)!yPhP^jK9I1(dD5(xjO%D<F@j6%xYOuDj%NX6pNvc}PQ7h_z(6OOyxxuVX$<}pi)Jy)$reH;)@Q|1UWNQ}"
    b"8!LF-OqS3>4Vt(XxNzgmZ>Tj(9o16=pSHqAn_l}wE>{ZCrsGyPpiyaRv<Z$r+gY=)CF0GHa~X?7v=ds0Z3S;U_^~%Q&6=4rzte_K"
    b"!j`9zL#rMIBnWf4?Ta9D4JxG>Nyt_{$0X^;doWsYfS`b@jeHRkqm*Q46&KfCTZHR&D<9H3lq#d@y6h5@#-gvd4SU&H7g7yP35NQh"
    b"PV5xY@hn(c=|F|kB;%8?YLlHc9TYb&E!Tx!^m0Owdl|}(SiBr#oVSMT+9sn<O)u{}(XCnO5Cx@B*G*Tvr*KKgKc_Bms^&U!;P!0o"
    b"T!0@nVo@%Z5aVpkDC~O)W5UNdS=dU)(Fbm?8zkI1AQLk>gCC{+3f@}*<<AZeDvwBI|F5WQGb%d{s-2!r!de3^JrHO&EiA3$$Xli9"
    b"lZ0R9#BFPGJDw6UtJlyp95U>B(N_qyr?gOLvN0Fn-4I5{kg6KgEn7{wxo%5>qRkh5mMolPVVzs~KDn*6el*@gWxO3-*M-FtU?zj2"
    b"`(|lSD`!9*SBz&6X(fIWQ#y?XN@`MQ0?KW7As$X%x!vko5H^?#S_P<n#sxwW9k={+oD3FwLdITNs8YF%seKY8z8k;Q(EatEMB~<A"
    b"-}mCCx#p7jy|W8R6Y9q8y*JMa5YVtYliTaI)@vCVaJ4RV?VK#FE#JZpz)OYol)0v^$k*^|Lvujg59_)iV_glxewS18y$m3E!I~mh"
    b"!6c>$Z|uohwfkY~Mo%p};bt0H?d+^Mx~&_!au2&w5XSVF=#n#tY1W+aT5r5LL46mj-f98sJd}dZm=cb0#Sb7s(#1GGCA2}g*4REf"
    b"65o$W)?Bo-j;_k>@tsg8FWUVU?TvR)B1PNnxP1iB{AWz;b0P6UHNS>t-P6@LY)0F}o<#*+QINHL4yCjN7Zt!|$yn_`O<gAAnG0N&"
    b"P_YaXRy;LPfP`1aH|&c#U@nQYp@ZGn%$7I&uA!NOY-zYo#^;Sxa=uLZAy28Pr44bpxwnQ{vUaz{SPdMfTS$hs4i77OR>!0t<&?CB"
    b"K@u&uhq1PFCd<u0(73SQXdf&M^4PZC;x?e7@R!FZwZT&4t$1BrWZsq>cg*Up0NMpG=9bjR_Xpu?--ALH%%)AYJu%DXmJ22OAcb@)"
    b"j5Vd0xI*t!L*pmXSG~W<%H@nWhDNw}PgT>T<-v>FF|mqu)@*aL?sV!Y8<VcX#yuK9IU%eRfmoVV*lmboR2IBj^Zuo?<I>j<Q=>o>"
    b"70UIxLA!~f=%>lVIq;HPIyq78MVy9Gnfp>!Ku6IT-};Go&ki~<?@$4WhHRGe9Z`1nsj-+ab4bSNHVIVf_>rsoics20lkUYgZYCOu"
    b"4CRo7&~!^pDE**=nvT&prJj}X1$4g$q%MYDPf^Ipp>7h$Ung<mhP)JZEM7Sq>fX1dauG_Iu;81$)-ddk>k(QpOwRyn^L<DTnSJk^"
    b"O=6uUcMAwVb!G~&b{5E*9}9uXWxhg>vY0yl<@T8a)vZ?Jupgd_MZejBT07})XtM=eu6IN=>vb9_L<oWF;uiKnjfM(3nh{~F8i_fl"
    b"9Rd6#)~Ev94dyb77Ks&XJN7gsbVIwUcxre%D0v`~horc2Q@CCufNC9{clFTO8}B;_0ThACTy%$JJGr@~_GLjXDrVfQ5f*LQyf-0A"
    b"v?b^=`dP>lxRJSjIWVS*c@cx$8)bRu-@C>%Fq@ko_3BGQr#$kxK1{XNH<&s*WTD*ZL~>xA;&utWq%(o6iA@D*+^rCTymcodl`k^="
    b"p6fa(LSf_Ds;&6mR?%mlayIeevojVt{kjQsp{|0m!Xsp=QGYHunIoAc$X4T6xRhFU0EUZRFMTaqo}XG!;OcjUk4d>`-19snw@~l~"
    b">u^l{v2l)gCG6i7Vj9w$rTIHDvV&70Zk!&(vVvSn74kBu+v(Xs;7G>S#byI~_Lb?KFQ2NrvXZlXgkJPhRgbZf-pyHu(1C)j)O~O~"
    b"Pi0p>k<WU!CdEiCb&sZk-4fWoOi!b0Uu+6i3Ei>*#SrOJ7phU}c-Q{0*{zPV`O53K-Q-CI{>R{nitD~v8g-nMOq<15Gjiq0f_xsF"
    b"w&LhSKk3xnbU~nC#1%;BQJclRsk8IoSDaKRDmxFyz2<b2x`uqnMA5BCucN7`aY{sWZ(617;(D5>Sb{;aR-h0A1=e?6SEkSyrt)M&"
    b"65sz!B_8G(?zl7+nH2mO+_d8~>DI+@X;_6J*L9PL7BUD{pOR?WoW*_#pi~Bmno33r^(HRl)LSX8$19&+LvkGls!^ya1VzsJz9J5@"
    b"cEb5SVe@Tj36^5KuXWNnku<OG(Ypgwt|WKkkg(sJ5eViA!S0KJEXch(!v?Wo?8Z5S(RA$)7Laao8%P?sPS%Ebj->NS&ufcdIdyIh"
    b"8N{dnI|31?#0U(DxWpQ`-zc_Ur0;Q}+kxQEL5kCTjXJA)dUgSY*OFRllVTSq%Px>m$fD`=9Wix_g{l|YTPIC5I`^km)UmatAZ`i7"
    b"6utCHLOvBny)%O1YE}{{Yo0PnvAdHCD665ph19;4$1*t-YD(-}i~KoteK6ZI*^;$fuLXKMajfK1xqB_qhepnEhHND%!Ih-V$T3dB"
    b"XR2fa5R6Ax#N2sP!)=-NfZmTtTH28ONh4?dPYe1Zqj02h8-s;T>S)G?JWKuf&g-F=367korUccb73qO8_WfHaeTmkIq*kavlkOL!"
    b"kojydl~LUe882-Cj|UEEa`&taMh=z-^+RBGtf20m1S0g>9|H)746<Iv`!cI=959Oskp$1CXkj<}28;AbdA1>vcc;$8MQ*H5zZ3#Z"
    b"&*omLd-I|1Ze=J-M1S(;H=nkY60%LsXlcu>JP64Z`W5OBJA>*{lD^167;$9e_ecgtU82zjTlpG0rg!m{u|Lileoz@R1nW{!hMw&$"
    b"7k<6>l>Mn|3uDE_?#m_iCrqI}v4OipI>`5=A25F~Nq4Yu{oVm}1m`W!W`3l3cIq;h%sQ0-{X}%LUJCQ-e&Z3teh36SAu_u|1zk^E"
    b"bDfNvam|jdWDRJ>AsU=fkP$I@p2`Htdn%G<%E<L4>wslCO)*!Qxx8DNE{r(>&32z&6!*?6*TZy6n=)B=d4^mhB&4oBR-lghEOcKU"
    b"os6XkwFAkf9vu)>3ZaE?Ep9-XAjnw*1ntufTRuu_XiTu6u^$+wWB6Gv-CXcuxtJvq8nrW2E}q;03sR&~ZD%<VgE8hOm6F55f1HJ*"
    b"pM>3=<XTZRm<0WeLNiiBV-#dXKTV|%EmCv{30rv*P3_=_*5<&BdP}e9f(uH9rp7r$yphpR_p&}Aik$e4cLaM*`hFYwBP}JqXStxf"
    b"<C|`lV9eu_ekm-jkz`XS8+{oB!Mi02qM^`+J%>^aWbLRdhJmGVWaf?!D1}+a+8c6`OPhxj9ErKO!C!ZBeQ5}@Ts^fN>ZxtmxUdv9"
    b"94f>Q+3{YJj!zy-T^@v8nZAyT<1a|~Sw>hs`e|t}MR$~IUv8XzSKbxFPnm%hM<Rf}U^1Z2qyl+@EU7k*73z5nH5q>aDNt@~9Nnm{"
    b"CxKe`8_a%^Ocy}SXD++ONqlm*DH25;9V+g!Vn#@^U?7hbH@npN&YoZ0)qgj8j=B-cj>AWyCjQ)`F;N&OvJiVs>3XPgy|-LD<8Oh{"
    b">*4+oB+P#vuSe*nc-<%OGJOeBZLI%OK_W;Lq~2ImWytugJgK4Slg8?B@F(ujAW2qn@ubE?RC*)!UF{e_a}H(5t{@9p7rJ}ifL3cT"
    b"m&zM-Z-)t@#<6nit)Mdy6$&+V-2^U^dkKC17CYkGs%aK8o_tv|9!kFD(igGulgdyr`B?zzfMeyy+@w&2QY<r;5MrsRT9vUY%EoI%"
    b"C9QN+*9}uYy>eZHfTf5yP7XAcorS2MAaPIe9-4c0BYWmL(sElR2?fiFh|toV$W16WI3nf>!EyxhiQz+S3g>HR0_X`{N5;xTCQ_hu"
    b"AjP|`Lrj0Bj6+tTh^}Ek9`I8VxA=sgLaT*UrI;p@PZ`S*G>?WimE1WiPZDa$FmEQm)dJ|%lQfz71L*r%RxF4+utF>7U~*U!`4B1="
    b"j1@Ls5jg}>0v|#84xOtsMikW;^qK*RfQ8+9=p@jcMI4~0PU&RIBZ?G321Gf8s)8uk*oRgSQ8*5T#9SbXPef6T6B;5HenwoD;_4AP"
    b"agmGaR6_hSqHyt!;Q~>}9TXglnc$c}CNi}b!PCExTM4Sq0pxz3V%6y|=U~U{G0o8ir&d+Lr)rJ`E44dVr$M&{7R1VLR^SefxWe0C"
    b"n9S&7D0ZvzUVp?u=_-tx0yqOZe>(grru7<h-T3xm@#WnOaXmN~gt;D6IxHGcu*?Q+4tUw6CudV^KIOHy@|H8`aTAX|EzzCy>e;j5"
    b"siNyZyXwgkSBH)|BNpE1T`u;II*hvVvedve+tesP2abG~EPp_7#TTEEnRsb`?U8=mCZC^>L{7`H1Nlnw@AU#ok8x>RDtqg4<FAfA"
    b")pQ2MuwC{unhEQ+)f#WpLL9i_9CAMgWqs?A4B|ams!ih0mew@iC)|ABcWte__Pu2<9;@-naEqXBX`yg!K^9cVeA7Pn9T`E7?>3(n"
    b"#GtQ;E7S1;V%5}yHcr~^8eSI?yK?0?e&ffMyBe2yQwUsVYRPSg27_HQE7o<Pku5G!kMbz8l{DZL_wzHDPa%AUv*Usni8su(uz(WS"
    b"4)$U)^-^v*`aG^or<La}>ad!ZOfE{E2{UCgZnbq+-rU5`x_eUJS8tnzirKFZF$wcY*Rb-`c~qnR3{oCc>A3L7TBZer)8-c|l9t58"
    b"<j_4}eFjYjc5RKXV^p%*ny<&S2oDk04K3L!<VJywUt^0aQfhksl-zy@{<6-Rce5=JqSEGc(F*%sDlF!w`veLQQynCvTO4+y)S1u{"
    b"bb`sH3(d-V_9RpoYZmnV*jsJ~4d{?9-hxVJAjCwCZLj0_BGkn*LUpYba^3)fzZkE)PUu&yR7V}{aGvj10jGgnsc+d63evD_a};C`"
    b"MUWPhSjeuiGhTNvITXto9G_Jk030`)tJ?8B9{2J1u(^a9Jjd1ak`o&FdxWM1@zQCmjWG*~&G?Wl4Je{Cp)=Yy4>_xe>8*#A%axxS"
    b"N*wMDY-9C`lqkdUJsfLgAsU;Gwq-hVP-kL&5wc~0ccYp~Gc0h5OH|D5yZ{!~>2b1wu`a<T1dosTQ`P6t3zQjyDTY%W!Y09SZvZha"
    b"B#mAJDqX55Z?%AQy&o-}cVyRHHH*c-N+Y0_PQR{#(HK4~&C1$AKwPv$Y0O2Y42^IH=S%&PZk+wG>3Sl?np^78#BL^SVV&2|40J^?"
    b"5tP~-qtQ|+V4&_$*xD5e8w9~X-uo@q2_RSZs(W)7SN&VnC=%}&sjNYiTY^=u1&)Iy-cwVT&@;NTb$Gf%zpsaAl+Dz@ZtNtLQ4G;x"
    b"BDcyt1;4tsK^G}O<3*IxwO!yc>ym@on+yslL!h}l6w=!rkHc8Yi36Q)tm=muT2kU<-ozOhGVuep(6a4cS*xU@YuZhj>CmfmRgM&8"
    b"u$USV2Ti*WYw=_uo_LQZo6%boI6>W|E7grGV()3u&M`8(d@fQ>m1H5(h%gRlLAUA37dOs&yX&tTA_gQUC@su0YO|eWbA?{)X?`uJ"
    b"yD*3jd8+O=GFCEpcQsJ%i-9XcaddFVb9qRqFAtdx!R4W(-Agv<s+nw?Hrpj+I;xmJ8G^<S1u#@Z(zS0i-qxX8zS5vre>I*RbwWU`"
    b">kfGsCxuIJu`5QSh5{FiwPY4`6~yNC?gtT?$5;?pBHyDx7evIWwO(~f4T}}9SWTXWirdJuurb7??{JWa?Wm=Tm>l-4@!(uSDucj8"
    b"8^(4+;)x}IplK<Q?o7s8MUb)M0=H+4<s3H!)VXQInocbRBFXma>J|6-290w9d8|EX9z;~DsE+&RLRh+zDW{1Z(a}nSgdRGDodZa3"
    b"Id;aY=n@viHws+9tf6V&>`P}%c(-L8)8aF9S}kcDp0`wwhrU0*)7TMbcx#nga<UL;L<07bNjF~&$U(E)X`z#yY<kQ4y6=R8V`OY4"
    b"Xe?zxf4hsD7EmndUb2ZB(y{NA)xEJ?8AK<>oqm(r(xsX72Ho%5;I2I@!SW_aES^ztMk<ATrr|f_FE1)%vNOkZ-GDL1&#6N{=<GUM"
    b"38{;2)l|W5&J%7WlW4Cc-8Itzw8e}B0Le&$GG*dEZm}Nh*oMx6ZKA26**~_4n1!bhjq`QfiP8oGz|P=kst$?LC^c30uvgrLrSgt("
    b"#F&?^@~bnV{WBMjanB&VId{4SzrrNJt)?<`<n<M(uecQ!qL(I%&u|L4{WLd9e|is^zIbY`_hgf6Cw>u-U7kZCR=VDJ)+vmuV^D!Q"
    b"5TQ%5|4CAM_+lj0(7aKn&=xL;7}Z`5k7h(=s1NfYqIS=|_$o&@QY^>2rW9)_L=CkR4uBG}sj${IJ7tIS-eTH(RQk_Lr6OMCd(vOd"
    b"dJSbKOk>t{(ZdBwzS!(8`c|>RoAwKBlbV_WWl7p!4Z~@KqyiULw*JgW*65|ac#owZx4sI~MH&@8+rzYhm{u0|<F)&#K0(mK{TqZu"
    b"zdjEjASTFA&0{QlL7>wC$<$AeCNn`uqIySwQ-zQThOcuqH_U13Xlcp>Fmn}<d09uL(0vMim4AlhpOBKjmFiQ){j#UWgg&T?)NPGA"
    b"Q=LdI2NjFIx}`hoI4GiJBpfukSZeLjC)>G|mZbuvp@f?PG&vj6-sfy9TgN&#-?Ch)vL8<zOQD5`ml~ox71IWE&_bbg^&!b)+3i4e"
    b">H2dob*A=hG1&Sf6u))T`{qWX%Nm-QJUg~JskE2Z^eo`U))i2-zLjw^$DJw`50y*HoDGTtTWvQ^j(XE^<te1Dn(qh~PWzW?6PZs0"
    b"^>kdt4rF7@Pc<}N>=1A<-2JfO@5T0L#Qh>8H+N{rKIRcc0asnf<XlQ}x%7#&#0TWMxd&MiYiUkV$B<t@7jBZRCN9(vq#xlMxa$U;"
    b"I%Hn#{i)nuv?O+qnQjMtUmPEN>OyS{*^#$=MYT9+rKDkyAu2o1@&0Dl>jpheay-|NAbZ|B;Goo*EKw@BWKq}6Z6q2e$chH5rE%4Q"
    b"cBal}YUevFGiK9#7eiQ0-Iyl*)vnjFqk&U+v=7xY6iMXE)}X_d_(@C&AH#Wb+Hq1WW8R9}LYCZOeGSWIPIu^<GmSWw)@gLMs_m<D"
    b"@GCw<5NoZsGu@68A&8(Xh!k|!m$3ZGsmiXK;dLooCpUZ<ud4@}If7X30Yuz!bct`o%nW!ALCo3&ydB!ud)n|tcKo)!7{^$0-B=9E"
    b"J@h?*f`jhuFrHCBL9clIU+jVEG3wGrg9+k<TirhAP=?1E+1bXiz#CZDSvPUDa4?@Pju8}H$4j5h?@p&|=Snh|<-JS3N%(Nr0}CaW"
    b"!JBU8^O-Jm+o)EUs`NH?#6v#WTw<bkZja;B9F9-Vg>;NUAZgXzZoiP~sl-ob7roPZ%nR`P*>hff<rXeUM%d=UB@SF7sBLn|bJDk!"
    b"UI!Y*RezhPD4-Qb5`Hfi@&0-@HKBkAejp8q;QwBMd%S1l*Lu8U`#csHis>lUXo3w(?2OObCF|1r(1nMw;rNlRN?%Sn`KliuI{rc@"
    b"roSQiGFGLYt;XY+z<28VZ+GukjbhY+x*M8AS~v}k7UB4~l3Zuq7ok2snT<t~$F2)WA2M=-9~;{E7>7>Bg7Q;k1)Y7Ct|z+@K?n-m"
    b"$O_V;YF6vrMo+r#h%r<BskdCm<6e(kcY2_Vpol&V8?!?WrsDM+I6ltOsgdMMz7hJk4<5SpwUAV#1caM$bk#^^jgUXs_J|HheXXvL"
    b"rX}Z2Rr<a1VfT9CHES9Q<3@zeAA?&H5>bcKz=R-ZO|@3}*Z~+hRGb_{m+ia|wB7-`dMJU8O1)|di))+e0i4p>(iaE>g3>{5h+(#B"
    b"8-+tK4t61$3#~2R+*vZj!K*-<B}idCpnJAx)3+PWwb{l!bQx{x6SrY#VZ*E67$9mhX*Rmuv}I_!u-_<lO<=q$xi^Q7Poi>vZf=6a"
    b"GX=qRZupo(uibxaVAIDj<36tz1PXF#6jEn#E#zi>yZuw9>%k_!-pm~(piZqJ5-iA;Ji8wkI|uDjU(WDnhh9M)rJ>~WX`r}ATPb4`"
    b"x{ukuSCB$Uz-jvAtp>a_oN+V!ERvC~EgFmqK?t?}rAfApIKaJd2GO?LVqNsQ<l0Mj&D>vZyO(uq0WI}_?U<!oDG5m;m<sNYjiDu{"
    b"*G2Pf&B4T*P*9&sTP0aEB7CacFx8mY_w*DIwr|(K9Tk0Vc@3#7_%JrbjEMJTjC<ltsAR`&FrRyXd)}J!8yVRev=H?qGib)x$ONoh"
    b"EbOh+oHc~@U23ZM!U!;jLxW3hD}}JF^u<;m%AlJ?S#84;*)m56ncJc!xHfQsPrLMi6xDoN<Mt*V<%t*;TPPQ84ZDuv6*tTJl<4Lj"
    b"jBTr5WZ=qy9Ja#e<|TuZNys^hshhcj%k4(9pY%gUs`0p95H|IFB2CfU5ZsqbWOj!NsFwOf#T7_3D<*`dcq3=-ks~2tOS;n(YQk&R"
    b"BL$&hqbJeP@($N~$|eNkw<PXvs>=jO0bSL@GVbFwu)Pu`Ba<oAfKyQ8C+CP#32GENy4qxq2ep_nXN{$X`*yWv*Xsx|0W(-P*-k#-"
    b"iZ%ywu_$QE`Wz(5TLF+P20)caj^jJUP3oTnWi5fgwhnG(Je!bs7Ao#W<{XNky2;I^NE*ehk>BStcHU?TaxqUJLCx!%ITPI*B(a>_"
    b"LJb6_xdpShe%Mdc3Y5MzEE%XK>%kWU7@4qf)_`tshg?B<dI8;bzHokv7VdUW!WDLybrWD4m#yvQE7XCjfbMLPC&%q(7!E-IgsQe&"
    b"CI=KKfuN`|<85BNyohOr+fpY?w_Ya+!MLZbMuck<P!fImb=_pR*s?R7bFyit1T6}vWPSrBzC6*hCX7|vq$LPw;1F2|WiZzHARS7E"
    b"Ad^!u@g2!j^8^GuSQ5|-ST!~{>v|2iF&CdGOWFXcFGnWZtQkVfY|9i}tW(4Z3P41)H+CpsCls7Ypf`5jSu~|}r-S44+E<zopk~v?"
    b"`>q$ADBJnSKUr<?6T=P++<qF)W+!2q6Wz`!+ga`traQyLcV9p&4dJu!Tx`o^0&2IKd~$P8x2g-3EVSw5EI9S-383XtkG(+=%VAlW"
    b"L4Vw5E}7f{N~o=XXKzO)djGa0HoIdh83$k%>O~Skm%(<%hRjU*psPMOgW<g0?}i|cTjLc%^zF!Ipxnya>DEnrHMuP@8tjN8qb}I;"
    b"db2S;46X&Dg85!a*jfa+)3M7?^+I!>fN|GXP?Tnaa6a1o=}E-{wW>fq8C@Qz!EXvj+T#mn$Sr!HRvBu7^H)|(SNPDB4CjH%_caF>"
    b"%7YG*^{5S?We^zT4ZNKMvT8M)c9TQ3>tT_oA_c#=(JeTz4rZeP>O+AK3^=$)bkuGh?FmU#k4tnK@^AN4#Vy1vS@eX&fS5L+P{FDP"
    b"G-f~rSrWN8fyLr#RU^3#DGALT-szyn06@ng_?1d;RXEL>>rJy`&#>a*i?{u}A>Z5Ss_oFt&>J*HjjRJM7me9e3If7M9BIld2#pm2"
    b"2{bIk%pp>5hhP?RGuC9=G-)$LGfIGKG@~GO<a$gC!T|3=t_P_ZP&gGhI2PA~l{uwrcBw2BI;1Ic??CF)k~IfZ??FH>s-cC(R0v9e"
    b"{4-sW(;aF8u%{ZDGd_I@evS7|-!FymXN-ATq}xs6+ga1sfNPODUGOU`J2qv-6@?h+J6Ur$t8^nX(z1bGuhYoX6lwWLRi&Uw$8kG_"
    b"ApeS4(61tum=&|;6a&wMx*KocV%8+k6{7J%>N~;pgRcyXTgy4HSpCg!Ox#Ni#wtL<O<+F8B!xw0*@L7@vtmwY3nMY^`z2afZdw3J"
    b"<ul?%Nk}o!3_>%<7abXWjER9mHfAOO>Uyv_%cO%Z;;}82u2^cTCup!Zyqn@=uLLb%QlRTEFpC7aOb8qIAu=;Fq0L)X1k6m{?>}sZ"
    b"qnE`DX_GuG1_KZFOarvALN1|<aG^Y}az7Nms~H&Y1a*mi!kppw2ux>m>GJK_9=lnzJ1xmLVT=O5@F1xB%y`#Xfsxq8#Y}JD#8AHp"
    b"N{4|G@0LZ#NtkdL6BWX;=9$f}5;%Ltr-p{*^2wh94U2JlE{pn2q9E%F_XsosM-=X0ZXAc@8z5~#iGzV>=q0HRfo4UCJr;#)QNIgG"
    b"J1#K`cZO79O^ghq@scST@8$<;lSS%>E{8O}F)5JSoWlGSg@jKbTtkHfK4jKQbu26B#Q^~<T8?Vjd;&Ex3BkCD41q`;;G>bkBOESl"
    b"Fjm6OFA98T6<S!8B$%0C(nu<cLsIIxA?7Y|wC$A4x@er`aombHX`3XAuH2dJQSAd?#@$~S!!(C&-Y~W)!KcM$4mrG`@=-T!s1<M@"
    b"echmMcPLcrcJBk_=H(gm6O^@s;SxwmW*m}IKqMbv>btVqf#UO8C74BeiR;er_B4#YXaXu)`Gv@$0h9I03hCMai)##6>iS8_#ykiQ"
    b"?`OIKsW?tez^+-3X$q0HPBQI+ZZ!ObwltHrt|j#`3vL#sa)#(Y0c<GD+k}j@Du%_x6sCKJmGdGK5VP2{YC=RPZ1qB{TN-9ba6pfg"
    b"CK1Ym+T5|%@JTMdCaWJ}C!nzPQWsE_-jvu7xv#>VE+g`2QZz6wsVs1*Hl9^YjJVx4){S}_RVLa4G(OS@pccEzc&lgMPQ^OMG6ZUD"
    b"kUgS?aH@}iwB|Ok)(umb%_^=K7f=!|TFnxlt$X7JpOXTC<(RusHzhC}cD6I@PfF~%Kp;@AYt5~#@LYwO>E<CYCeT7qnLr<0Gp>eq"
    b"eO;i_6j%c%ln#PY@xDTC#t(tm$OSfp4b)W=capD9+o6upVeWz%Bn9dY>Nr_&P{2@a4)LBUZuWSq(?m1r<CCu`UV6t%FM>0|NDDD4"
    b"PVjy<1fup5Di&NOFDB-pkA8A|^h5ag1R-sZMCJXe#o;OkE#CZw)m@c0-;*X*G+@klCku^LMbslo*sb<-OW`03JQJH4zb?xXftHvE"
    b"CPYmgA32tp6m)y<LS0wC*(vxm6rfk2C?K-^1U2h|xUXdY*B_sA5{FYJu1IGSzch8(P>4L3x`8qCv)m8lz{a;2)`cbqLaYvMOR1lj"
    b"9v_WFavS>s@iill+h$@;=r!Ju8-s73NG9`Mz~#0j3MIbX4BrMzAm%3cwl!!coA|N^anIfRVck7F-trutPCPC$JjGI-z$vXw^}@i~"
    b"IdS3(39u=jrvrDvgQwG#0pB8;8+$Ps{lPMf>o?ShqZ6xu`BIFpUt?n>k%>bgSji-UKZpv&vO`Q9k8ms&I6nQ=*u=3E;`Pbf(h%em"
    b")x>w}ZQ)e$J{Ad%-5+CiUMXMW`H%Asj>l<M*A3LL5fJ~S0yD#M4^vN3@feeI_cs1{e$2-4`+4F-PBnhZHz}N=js~aZDMyLsEaB1}"
    b"juRZ)kwP44<Km;lGJ?V}U4cWA7#xydM0230fccgJnN)&w>`>8v?{9oOrBD}TJB3phMW>*J2~6GK)GHgiFcvu<xRw+Uh?&AzGI7k|"
    b"c~W|)JHL3Ge~jyB;FP9hkn1U&lDGh<qzX2OodCw40ifzasRN`;0ks*xd`|(cL?Z-Hvps^wKt~TCV5vx9JkU{~o3|wGNPRp-^aQEE"
    b"_lw9Ig71#R@l6NN*&5EvIHnsIlNiq%I2PHsz_E>E2pTY7$MF=#Z>xhil?r%jgHsJ0iw7K^a6Dq5j^od)G52~$Fd*osJJI-@HEgeE"
    b"j5DsGdA;*^!!_<+_dMQljmQ(|I7{Lh8kIt5wn%)VWjH&htBZ$0Nv>Wt`NQdw@9|G({GNgST14naZ~Lq8Q|!>~=W2RjFCCS>uNzih"
    b"x<m?8wa!kNURdCpGOXuoM6sOG$gG**OC>{kOURfQq4bW%VbncdTB_qNs%=uNB%OP{G?K0fiD?|NcQ_~NC%)Hmg0GZhJjoBvfD9>X"
    b")zR0{;G3EutScQILz4=X9+3*tA_ek=M95Dm$(ASI>gWj>F)lt?1PrO?5SvJhV@CRW6hIidlO%Uras_kiR4<gqz*})qDJ7A6gb2iN"
    b"-nr1J2wBIx)ww{QK+@|4RQEs`7ap_!^*a~%F4-hCw|?uL3ypCRusI<$3gCifFD}@>`rA7{WLXC)Xz{J}twXMaEZyZCQ34ko)WtY?"
    b"=YkO~$v0b~Ac5rh_FP3LsxFrazK>R@3vGUY#7y;XE}pNZm1P?&3b?=*0ape|%!GuAm*KmEr35X)gP{M-MP<)2K;TW!sG~t$c=7`@"
    b"aIvBGCr-DCVi7R|z%MSuO6;j9N~T~jT~O0Wn0ew&FI~pBp`rr46B#<B-W2}eB9V2+G4Fb1&~hnOeu1~{67LgVAPZcW5ETIMI~Nep"
    b"MNz(4UL-t8|LLA<<iZN@BAdv2<U)1cxxjqtY(aq9w-%KFumCgV7E=`z5V(_%G@qou88qX98IdKSTbiw>MM2wtATu(XqSI<I9TyN4"
    b"#Fs8aQdAm)4+>B)@8QFg!1L6%&<TEV!i%8X1J=PDUb?6P3qh}Cy7=Y-LJ6o}=_?^&Weo9j$cCixQb6@4dh>_S9x;l0z3Q0E9TFr9"
    b"4%g01nL@?30np-u3%z21joapy3i!J0**(TKk!fv8FEY-l-}Hjg7bP5`V5*n&O5c7Faus^Iw(bl8XiW*#8=i&^+hb`eK@*S}Uh`W4"
    b"U<NfbD-_5>76}IASrM=|?b-#t;j0Pp;RhG&9}e8|_$|c+bLn|nxwPcy%%$s_YZA!al|{)F7Z_>fP9==w@xpv)nu+qM;Jq9mlpI5%"
    b"C3H!Xr!K-Loy?5l2l98_h#VOuWO|rQnd&%vi}4Bot51u1{K^3S(?W|vP%~y#Fy%rhm{IcJqQDyTsem^$EdD%n;Rr0!-XBq+L8wfW"
    b"Lg5b*<KhcqKtdWnxOnMeB|+VuJQ;g;&pnwjT}TPOTY3WoKDp3qT=3RC`ql-VIWUugOEWHF$G{efjEk27lpjL-sS6h0m@Y8V66`@s"
    b"@~M-cpb6{37^(5MF1)xEzwi^6BL=u%;)MXD&W$FEE&-lo1o_a#w?(m6>|0y%&;<bI6A^WRL@y!XgJ$5M^K^!aS*C!v{wgbIx7U_e"
    b"kpl5Z;Rtk=y#jn*x{z~$xDQV*B=UG?IO+nzYpnF2feDU*AVC2!>dO|yHgsEWy=U^|!elYBsy#{*BJ@g%ThClWkv_U4h|);xgisFD"
    b"6aEDkRjR{W^)o_4uq~j;QE&~JNC)Ubsewz5#nZc=6k}l0(Ha>U)nT7dNZ30>DIVkoAv;LmEWEy>d04OW@(ZM7&W7TfU#N-m^oxf@"
    b">BhG+$OT4*+1+PKg=}4~p*7S6k5Pu^)Nn9_pYZ+Pl`gWEUzi@4gPO0w92k^@#4+k(hXPZ5Imfsy77F$^OaVWu&f=kq1Xap2m=yf-"
    b"p2*-AjtEd9XW|pMZUh3VxG07-T_6`vOT<Dzvxy6JU!uREski{{Pu~`GsOf?w38+LXdT;|1>LO+ZgD#syzM!9xXLx-nfYwWn1ZyqS"
    b"vF)FTC=CYU;z&fXUs;$azs^g-4Zh_@IxfMpQkx;A2W(na*w5$_4LS)2$9o(PfAlvZho=fWW!_+_6ymspV@Q$-;T%k$_zHWG{rmW+"
    b"(0e<$4$s1u%>I3RLg>wDS-w4~#1;>9@oD=H(DD;BwhHf{{n)KQ)1ROrt`-$Mnf?1GzrocQK~u!!PoQzBm(pz^fcyx?*cWK_gAKAY"
    b"mJ%IbyiUSzQt_qhP|MWst=S|+pp^Uo4L!>PwDc1+H8)NLTK@@Je!@di>o>g~p!*E8=NweIV(D8T*GLUoqgGIaZDk#{2A8E~To-DY"
    b"$6I4<DuZ;nE7yx@a3*4USx(CnRGehEi%#{$`<B8D6KXGR^faG#zK9rPy2?)xzA^JJ#zeR+CzQv!1;)9-q64MNnS0gIsl?!p#~<gD"
    b"g_>WYSrt(0`>Uo-5>+*H4&aLUEX@}hPNVXo)ydg>IZEf#GLJ-ZfceLY6gQ8G8YvF$qO$S`G8It*&(GX?IT%2tF;;_ftht?W0;s%0"
    b"Vjwk@H1qg|=(+q+Pr~0qKH3`moJ+g981SQwe=+xgzDl0+sQ{?i&n?wAS-d`Y6WEeRTyzR&)<IW;Tf7_GfGck~wYJd=DmA%t)nSgV"
    b"T4}rkDX0NAf?&SbM=1y^(=`gmm2-R(h|^N)8*Rf@a9XGVi;=kM=K|=(RN<;X!#~#7ip1RV6DNRl{9NWk9o&S=h;c!KSas8->L($9"
    b"f5QCfH*$Vi?i4TqCz((AG-~;H={J>Xnuk+2hjc(D(@ra#md8k>he*>Chc~49^^vM@;e<+lX8v?fcUPuyD@m5S;5MIzNwiari^@;N"
    b"KL2Q3l?r7zbB~K%T!C|#*=$xbmswg}cc9;T8x<E%hEWJqg$kwsh5@agEL+NPDOQ3B7zt4ajDD}HmHxmbPtjDlM-zGj-ErZ}0AbTf"
    b"G;?pOX<pY2faV`^CBcj$wfXo)%5jjLbV(n0mF(5|%s2zuTQqsjuk=ae@(Kb)4lkpPK$x*>)@jjp>x=ig%BJNJ>S9K(@!o0bl02AB"
    b"nA+_(zd<vpR&)`y1b($c^hD;5af=7k)?p+fXTXg^>x=g&dtIcv<xNOlt~QmKS<Gjk(wT8vwDkmh1gNLhqUGjbxG1E2DY5iN{9Uk%"
    b"cfoxQC{P+UN&tMShUU$^<m4J`=zTTqY(YO4`{8mUFW`02KU*_qf%=FKlW?bO=WXDAXB}|fL>x?YRoQ}$TakBQ<GRo^_qtS-6HWzz"
    b"T%%on!fDI`^SDdCJw1gSlz3C+20FXL|Ao2rQ8%EM;0z&?gIEY**6(5@NABvD2I?MpVP%XnFzRXNzMO%zwGA$sI^U=#^aNoxV;ojO"
    b"yR%?333&F~Ga|LU8}+7sM<Pgq=hQd#K`C*wCL{sRzr~NpO1yrP7X2~ML<uD9iAax&J@AI^3a3G^Z)3k5Y(`V$%E!h2`%=>}aMg7a"
    b"Zg@-pIS3(%+wLQV>1P(uC*%&s$)WexL0RHAsPF6jKV4t<n+a*XgR-s*EjTYWq<kKKUJ5Dgw4CynZ<5Fp)ppS;`NdR7%-e&6_k8mM"
    b"H22Rz`~MWQwfP1;5rrgfL6nB<S~r26!bJ`<=8LYG7dD<y@B?MbjJIaskMSm)T3;BY!&dSF4ad0oEMjRe*Z`__{+<ZRe34YA>b_7>"
    b"9bR6(@FYbw;CvOWtMm1-l|m#rvACzvLmdrxGr{|=1-=K+WHm8_({Z#5iMxlqQAKJG5(I=)@DqtGMBGhC<W3t?UvOD6OQigg1t#UR"
    b"c#LakmYDbD!7kd6L$o)O@q~1&-C194s>o>W@%Nh29r)KkhfW)l^YBr21Y4OnL3kswaY8}jQD;~3QFUH>(@nsHMr5lKPK9TT${-v<"
    b"dIL&TnM|jc4F_#(q33G;(4~BK+r|+KsY<{uR72DWGLB3@Z}Zu)zSRocta3TXC!m9EIIZ$iHT7`O#Z$u0iTF!H77x~TT{!r1ia`Nf"
    b"T$frk_GZBet_Q&a3`~73;VpZjaqit4vy|!J0<z_oYV{*?UJF5|GE_s!P%$(I1^F81QkYpcOLDlOL**dLATUAHo<jX5IbHCdda3RN"
    b"I;y=3LBhemO)tAuy=Apt^RvHsoqvp75G*8%BWS3!wuerYpO!g<(|W@`pPGp!9qt4dLiTLQI$5+SaK>HGqMl3OItU4ba>j)HS_>7y"
    b"_%#sF1b?wk=dB;tzjtdkMB_8liJTrIC_SEDT)8fF!07KwHO0yjEy%<eh88#kp9weFKi$>;Na7d=Z+NrT!#L?#g8twZSbUzpub`q`"
    b"fR9F4)jn`o+6zaeM0UL)K(OQ9mNt?*Yl*)>)z(BG<hGONdG4E(KzO0Td-@go4^&|BGG7m5k(%?&Dk0^?J2|PG0>XeO2%e9{ajLuE"
    b"2qT_Kl`oQFv<<9@b^sHz<Uk48a+Em{+K>4P&L95h(k1<3`8>Ef2xO`V4^X8kKaT|&9J`y`bDUqmYNswIC)L84Q<ySg1x}DHsV>F0"
    b"$D-)lyDTv*$*v!4*rH|SkV>TZ-(Um)(=x%WeV!!M0=3>Y6Dq-ZNK7;jAuBAW)q;ux*&>2$GUE99PCjgsye#m*7qL`4g6jQ=k5$uS"
    b"tV9x96H$yjgvtu^SXQJw#&=RVh?MblA?tEpe@+zz@)X*HaYYRjoasfC{N>;!e<J1YI$>sUN@A=<He3VDp;*qGm&Mh6^7e?_BG+Kk"
    b"t8{5Bb~*T!a?)XXtOZOW&Me@t283#M`xfz^ouRBuA%sLDZh8Nanc1Z`jO2PUoeVTq&R4-KfyjQ>mF((P6|CvtR)?%eFa$)?0Yl;O"
    b"mJHd$bFub-)?hg^p+(5=u_*lPHheW@W&d0qaPwC1kacNdF^1Laq7^}u_Y>$8`+iGlLFR@UZ?MB+T89R640?)N0TvJW5+lxTdB@+-"
    b"dq>lsU^;}FubSpu@MrfPsFan)YW4)dKn6$<EPlpv)P`c<*+Q@%7_5Hg5BlNu@-muP^$i@)gw42WFVk4WMkV4#kf)+n%7Hgu7rQ>x"
    b"h=YvfFa^rY2~S-agab{_;?a%ZB7m;AVMS_C{L~GcUbN#RP$EZ{Q^%8w+lo9hubE)y4YkGzIq|b))l|z7zfg-L$gRlB%p~0BMffOF"
    b"T{YN+nAb#FUqNwY-T>b)s#}~;PpC?UXdxop=LHo(m{~N_6D-o8>!@51dS7UrZ&1oWXk8wbs&Ijv2<f)N%1&lRigkMHHn4s(AQ~^Z"
    b"dBugd0LtfDzKM6(c|%PIt(V^_phDuonA0okq1YI>1au3?5=`&_8sK4Lx?k+xLg!-dyg)Ctyr@bM(ucBM0)c^_a0vtXG7HFI8oA;P"
    b"PS7J--1d?4iqYM{hgO)ohVS==Fh<QMeYWsl8L#=c4?(VMHU1k^$J)~4=w2<$KIi(Xa);XE5bynOGkN5%`n@5Mp3$?v^Ud3s`!VK!"
    b"j9Y(ke#cTU1f6%kdEKDYkunS<7}S;IK^@hZnaH{SFq6kPmHiEXR2Ak75D%@%giifjPoiC!M(;v{z;X$v<rTVhR)_0y>9`4{pjK$f"
    b";>71&sX7K0Htm3V2T&ASoyE>fg1viytXW-$MH-j`SlbpzoBpiNZ%}$*=iN$Sngb<0kG_*&H$L*ME7Ta^qRH8pOH)@MBD9?|<dhV?"
    b"E93To427DWNJVr?H>a8d6&S*(yJsF(H^DICf^mne4i9cbs;p){{cciX<WeoKOI)YWs*)eei$`Fhkp^u6#<VFelaM-^XN(HKN1|yz"
    b"@f6DLd_nQtg4zyOM@(N1$uyuFU(*>{%#e^ZQ=;fsJO-h4hcS=H@pU?(&<98N=!Xf&FjcKheO&sASJkEa5GbqyO*Q{@z82%$?-(b6"
    b"Y1G^2SR7Cfro7NFP>Si?=u}rB0celD2=@}fJZPmc0dNq2sw@c|Boy7a2=FEq<hqUqJ@)nr;$Ed2wgd&$YAq=!m33jYI>Nni?1yzL"
    b"fqU(M!wk!+UQu`@h4+fq!)3gxEB^_)vaE^};SDtC2h0Lv88$XKx0<|2rAu6fy1hL=!s_c*=U$`wl>sa2zCj0SaEAa7LEi<T84q1S"
    b"{tpHdmovP#aoZCA^=A#uPDQ?II7|;X&i^!Km%irn47463Z)2~1zMgO1FRg(t(FIvri<n=qdpK+{p!$t!=AJzMW3e%l7^@>ZKd^(J"
    b"x1i{F0@IvKktS8l3eaX;c`$n{2b!)QRc53ZhRdbw?}^`0y=p#GJnouZ&y}z9K4;a}xV@}2pz2(E{y=tFu7}>v@0b8anelGq%WUDy"
    b"b2!EJ<lJ_Hf#K!O*Avw9dYJEzsw9A8EAY$u&CVIekKGECGm#a~ot)6ZbSJPByv$dOv76;4fY&|V9l2~>lbM9RNuWeS(8HUBd*&F&"
    b"dY|H*NrYEJv&HRo$oyzBhN&*j%nZCGhv1|v!=DPqgT`h;aQ_s1x`zHZPe_j2@$h<49N|_<Jl024^11$ecYb>Pj5u&n3eR0*>|+=B"
    b"L&q5|q<tnbCC~=I`K0>A>dJCzKXv`5&!2DI{=f41e*_KXs;yoXS8M_4vEAq~A^9_!x6Ofbt)P$Fp2@!2`-WS|V&YJ4jmJ^2wz{kY"
    b"?30)lxC6HT*knj}gQGvVk#Ut4A6NYb9XvqeD;of`n7lw+^W|f!6Tu&eA)^}TP6hf2uK;*&+%VALJ7~%I2EBU+ZGVGq9p6C@zDZr|"
    b"-*>=%gC_dgd4j&ZgQn%+3A!D<gElqp33~NT>f1uiH|WMYXeC9^Ouzl3fE%5GjpI!NW1ch6sBWp)Gvg*6(exGWJ!SCF2<-0aeP7~`"
    b"jQb=`0hI2(K=%xRQQa&Q20H%+{fVG4hKdX{=<Wr2v#PkR;MLI#%NOX*@g4N_8+3-C4@4q#kDw*}8}x9+r0^uw`X;sh#KnW^aX}eq"
    b";TyE@5Xia`h*Tix0iGYDK&3v8n`}O9Fx@7PF~zYY{Lqb}3AjBQsR(iE@HM6}jzb))E?i1aI9}pdD`70kINspcK+t0NLN%m~H{FQr"
    b"(i2V{At;I9_>N->K~+>s8iYgYHW?`p;|v^2IHnGcXE;{VCUapJr!cOgF=&&iu|QOP+|J!(RN@mBI3BWbf#U+l7LKLxpPsi76_mr|"
    b"&2J>U+0RZ%j0z3MBG{259dJx>jCSRaK3?j*=2xI*I94YF1&ZS(jy0Sw)_YI(Q(1Tle+}Ld<Am+8hB5BwfoOnZfq`bIYXaP0Qpj-U"
    b"g{8|+T@oC-I99~>{k$~BQz4#GZxme&$0?3UiBy}&6;rDrQWP+rKjC>3$C8;mU7SoRzi|#^MZ-5Vw)olrtr-0(Z~*EYjaPqeaF!a("
    b"xY3nI6Q2nzdHw+Wa9z2iPKG)Lrj7W7S4R^)L6ZzY4|V+knx6BDO3>8=_mc|Wpv4DhusFkqg!~P9z+9Xq{;*yPu&wbg(Dw&u5uaFN"
    b"0)2v3Z$SmxBu)JUY8GFh8y(?I3JHVvqxTdAd{}U$3J+AGgP_^KE;gvE#S_(#fo6jd3E%d@pC6z>z?@sie-c_Hd;J?UX}*;m*6jtl"
    b"FPm?m`!6X--Th0zjBAn<Kl2R)w9E1->lw<LiqaERGveL^qUq){zw{sZB_#F%^VKOSUS`28?nm}yprzXj^zHZ#+SgxPNDqq>i8Mjo"
    b"WiQa<-8-q;MtaXT48-kGCTNA&$E>)0ftK=zKqR7yCWglsXxo029l#74^Kc_Q;R!(M51~m9(3fw}*8XX6I)avD2AXBr;RAG^^eI@J"
    b"HF<%)Kgtdb$^`8_rggqSJ1;d#s79%HQEjR30>OQD4*_$Xr+^8E0+w~>39tStrk6l8q#6<+dDPS<dv4_WBYlIu7!_y=Nns1uJ1@{;"
    b"=K&A?nON^J%}F1{JQ;m1pDs8+S*tbBPpT8?fG!<>gYLhiAfpsS@`P7MGip6R`-DT##y9Be!{Wdh`Urae4Z8UNt&kyFoOpPVYKjkd"
    b"Z&BciphuGz=puRtU3|-0d<kTPfk-mHLEFn`_}n2p>-JYq!;~*IQW@3Q`v%?kwm1fwdx0J|ewu~y(xp+wxF7kZvJn62g7o2nkeXQF"
    b"NK)tNC*7CsJRL}rzCrh1x}&5r3;!=_==~#btchMMm{~kimAzR$>#(o%gl3^U{iItJy2Be0FKU5i;Xeb>=bvlnAsJ#*0T%KCeR;Ux"
    b"fqY`2YfN5L-=0(#q(G_<FDXdo%i<KwPhx$6_$3f?@)F1l1v0w5K$qX)lcm1<H)!=6G;`@n!0dOjH^!T8q$FpXBq4u{zp3s$EzS{r"
    b"q?+jAQy|$(z@q{qvzb2gk$rnv+(v(oY4oN(W!-=DE6qoY8-9bnSD>Zl12mT=4*`!SFWp^Hz_R#)S3@(1-a&icpj+>tY4{C#^$uE{"
    b"yg)Y|ksibG+qPjW;a;E(2AbY8VqtU_^>5JX%Pc6xVrug(g$HO_kQkqH{M5sr+yLm^Lyanw6&BkOn>^G=HpW}{G#Ti}b0yhZ!frFr"
    b"c-KQ>kMaEpO~v91^jLh4%mnx8R-pACpjEaRmw`S!K|emH^hYg#pzR-^W$^{N#hzRI{siBkop;cG-a=gWo7!&T|8xs6-L0Rb%qR*d"
    b"lci(?{gyCD3hOfN76VS|N^Dd6gX{msDu>D{oK5fqy+Kq46Cj8E&jkA)oApBn9QScdun8do*4&dH{Y|auSYzdn8+9L*zk-$jc!TDl"
    b"SLHZbp-AMqu*Q##pnviC|I*UX-)R0u^EaBm(fp0(Z!~|S`5VpOX#Pg?H=4iE{Eg;sH2;4?^W4?{FTeeZIT-#C@Pj{Gc|0QFA9Q4k"
    b"!^y|LKeqb+%9T6^pMQM(63_R`&2oNT{Q=|O7n}VraB$FHw^qG&uP3xtLbu=M*UQ0j(P?#rF5j9D`ocmO%m=IfLJ)fKito33-MHNr"
    b"7M(?}2VgqCJRd9oJlzV<?yy|_ah@;o)gO!e5NA(RJ)z(4cIKV_Kxp;my>5$J#(aAo^XpYh5ZcSuV$kmM-LA0Y;`v%=!+&wNx0<*6"
    b"oql@}FYBoK4^*rD<qu$K{*GzQ#mnAc(ChI6$MMT<ONi&ob-O<o261b!SoVRG)?xuzdo5mQ3o+N3x7P6@?zQ{<7S~5izx~U<{L6B+"
    b"{>TsW<sZ92_Qw@ue4KxsH}m}0uhsEz+MEwxw?DoPhx2d$#t8e@fBjeSYXt)Sn13Xf)#?1P{yOYF&gtsof1J~=)#`tIWcx$0|1fm%"
    b"e=b*Fo9k-%!3aP7<72<NuD(9*tFOcVJkFQD{|kfY!KGiT-F&m(?30h(Y6loUHm8r>{40ZNFMB|@L`i=vZXfRE6kqA(^gEKgS~eN3"
    b"e|!MkJp*=550@lm<ScII)%@#ge*0L=;|yV+fSJ`tIzLq;077JRa|bN({5X#{=iBce6OFVwT?TBkKd+K6IQnte=eLjJ*WtQ4eZ+^a"
    b"uhr>z*e_T6c=d5Ud>k%cA6M>oe(({et2jFz;6h;ba7H>9r1=H@+MhQu1GZ-LZT6@0JkJ3+-JI8#eF>C(EsHsjxZZs2@Q>f0B4^)B"
    b"(8u{X%{PmW&F*;kI)98|_yG+4fqzs)S0@(p)2b`5Q`MjBB>o9*!)E_U!5__!U#=hzu(i!${|gQuHt`F)7*U_#>i=L+nm}c~+Rt}D"
    b"?&0g>kAJ+z|M>U=nEUukpZ#AIBoH8o17RJ1UzMBF`Sj~=49pR)WQeMnoAt+hfBW@u!EZ2FGQoo2UI+i}6?MMm8=#EYh%&$A=U;!("
    b"_wiwO%vWHqtMa`1+Rt+&tfr{{6O3<tIWgPYl%S2(Zn0XTZ6QBE&hc_S{qh^b@jL~DGa_n~J*j<7K}ta$zdpqvn^cx0S^9%^h2K8@"
    b"kAHtV`6i?Plp*;E|D6j)&$mT^5YH+4&|!Z-HXihY_iff2M*n|Q@<o|%z>>><eEd3JE`ga-U6IR80xtd=!h<NZTYZ7!|CdCg`Tzsd"
    b";(svU|Lb+GCZX>OnB#uk-VfjhqaK=TWx>BMAZ)H;h`fI()Ca16d^~J;_3z%-W%b(|&{Y|)j^~eGgL!^g$zNZGuYY_)-|Xk7c(eJP"
    b"9sdno2d4j-sQ*GIEY^X*7#08a@ykc!CC}d~7Y3*=psW0}`fmsV#D?Ph9rSzt^*8wX;{;&~t*FlrT7RDZ*L40cnTpcg1!DLD-D4h~"
    b"A<7{@7CTQri2rBWVT56f{)1ih>t9OTo-nEY-w^5#V&@BVvx=nC`RiB2`rBU!6eNX?g|z+ll+Opor>`pnehi(zpVB!*_-e}U>8h-Z"
    b"{8u);`um-}|B|*UWkC2i?dIn={bzD}df)H!<8ifL{`$`y?jKCHzg3r3S@z#60>+p8xY-}XvHz=mI>kKSf@JvXV<tNDe*zQqy+BWX"
    b"((%nDL-G6KkygLy!YgV-{C<p)jsQG=B71)Xvgp}v?eu0hPgZ|y_Ui*o``<6<znmaJ#;afc?So0~-EqgdWx-cV82&LPuBVgHFK=NK"
    b"9ptaf`vpnVWN|pQb<2AL@~ER~`2T=Ru-lx04B%j5`>rVeA=;*?d$p-7$M5Hm*#F3(sK{aVFY?TDiRdA*74ScNE0Ep)i@G=4ZsbT3"
    b"1>f^4qNI}*Kqd%cBe*D`86=6!M2lMiWJ+p^Cr%&`AVUcvpa_6VsWqqW%RN`~G&8r)ndztL(+@LO{Tulw`hxj{vBllPJr)2dsqXZk"
    b"N=YEX-F!1QH#4`T|EAwNvbDOzMTxoNRtDV@=XH13(+U9+M^ECdHj7#bVrd-YJtCkX2<gh0fFEt30uheGu01}l?LFGob6WNaLLWP@"
    b"8>Voc-TP(<T2;VH+z{I2aGMfYpbF!R&6@;%Gxq#sRFH^Pu}lnebo5d+uC>7}XP-1Y;DGB5_{Yv48@@({-2SPu8iu<XhTAe>=slLa"
    b"m{WJ^4QB+5l0Sx;Z=mnKR_uo*(0d$q&b!GJD33GuBcKp5vQ|bBp4!M?ETb83B*B#fQyea53&)>(KR85g{Bem2=({_Nf*Uxwrq1_)"
    b"=kTf}top!bo)?&L%bmcKTl4S%{zaxmay~wgGIw?ZdkulcNGz8##VH&P4h5gydz?>^frT?7^0%lz#K+1GSj;btk<SG#cjQm7Wh~J<"
    b"Km3a|_U{9ax3Wh9L~I2MXbnUKJh+h}B1?z|$riEO-}KKdnmIa+tkH5Z@uT0u5et5VnO>7D7o4kKS|{CaoHt)PufM(M4Og*aII-MG"
    b"8a<wN{y4T`cjChwOaml1+|<g`k~a``a{VzSJB}P*&f??x32<<p<rG*ooD)PiSalqh#0p@ILCj%<@JKZHLSWI^slcGI7^5Kl$#H_H"
    b"TV*Vk7==CILCJw&t*h)Nxke!n2T6NnRj)5+INywBD40(V#F{*S@a9_yOaeDSaH7Lv*I^ITrkhXQCn*f4Wuyu(X@}Ge$u@fj>j_&Y"
    b"1|(l#V>6Iw0uNx_;8{R3=2}9owvdG2&`!@TtjTi952_NSz4;Pma3g_SjDWDdgB7dMa#o@a^1FC>2SW6dc^K0KA?Z86JU$0j0#2f4"
    b"qjz#B`)6kkPAH7Plhgf5zR>9;Ol1%e`Qt8K+5V&NEdiSxluM$eho}=9b>^N{9DeBUh&zSKuvcOtnX+8!g<gj!Wi$@x<v11{SBU7v"
    b"5x@9!@{SATOy)PPb348ZR?z<lrxuph`O9VZIKv`rauWEDbKhH#kX8~ac%^3d+Uj(y`u@%y$(QOi&K<rH=UHpN-L^AalTjl*RSbA_"
    b"o%GC8i<dK9kD@I#k#fsjSnK*E7Z!=|QuM?osS+kHw+3!wSu1w|uh&=0kQ-yqT-gbK?+{my{lcv}Ey)EkNQkKS>~m{tYYT+sF=~Vw"
    b"O~Jjx##{t<KE4xl=Fa`#JM_{C<FPY_v%Vw<$^)}i#KS)>=cIB0vG&KGDpG1k06uK<(!C~jKS;Ua-ug3bYUiXo{Hm-fOx=+`Ez#MR"
    b"RKjxvRXD)6QJV*Xye0y2$v#@*!H+6G9t;7p6S;;eUg5tuMJRneXss@TQZy!^9E9-$?skcOK{soU6Z{}Cwf@P1g0Eif;<wskb2otj"
    b"tR@4A;(7(n`8#a@ZXEkS|F#;n)}HmMgKw=@7XC_PY-+NEZ$yjbSFakP#kl_JRedMjdcB#n9#5yTb<wzh2;Vh03Jd~ltOOW+8o-@("
    b"0H-78A&kZZ6O|dj6iz0<;B{)+M2T78H`$56daA`nUW+w-2%}76I#S);b<B2h*5b=Acd+$j>hn4x7Ohz?t8O&(Zan<==|(aiYdSRY"
    b"e<%@>MscHJfednE^oaMflK*+DRBWhaSFjq^5|zqda3^aC@b7^K*c9aVc#zlNf5qU4$M8bb8O|2^9#ybEw}$X;>_%g2&>tRdy|<1p"
    b"`!BmkM}1%x0+9YdS_TRVym}nm%(mR|_sbaQVpRcHLa(9@@Aj9q$358QUw&C{sP|K3BRlkZt3-uqqLcSbJaXPhk^uiFAZ3<OKDQp5"
    b"*4gj~nb*hy@w;L@wyg91nFDL`Sg%>J2eN&L;teor&tx0T3M^v_sSrOhW~PNN>$P$2%N=;x^c&+cwtYFzDbc199+x-*aVMuty-9^!"
    b"DD=5?>`xYXWm;6GO=Skb&Fw;Uzh1*GHdOy<a&~d~snK}^qF1<#NuUHOjvCaY+@2~I`%`8-@WzR?!eUY{Zb4o|wOcT|i7mXLKxD$A"
    b"AZQW)Xc1Ptw1%&B79hqeln@qVc!;aQh!KSkaVL@aZGOEiQOwf$B?<g}_ZWl?^WB%$`~Fey%sL;O9rlJpvz|5l_7vJYzv!Qx4pT5K"
    b"JQtzC!@-4>f@xiz!;7P{uTQO$-sz?J?zs2ng8KRP-GwzgHv9SZ_0T$n-n@nXQZT!{q4huQ>{r`0>)k(^?~ZyWXVw9T0@j<aU!R>_"
    b"h<AL-i=z#%I&fRZ<xZ#GCfy6pE6rmWSb|bq;n!vJU83NJUzLUbxG>fDR9_<`P|ypf74Oz8h84@ELKK(=C<W4`Z2<!d_<<arCD=fq"
    b"2BWF#eXwq(PxD&~_`ngK^`o0CONQuI2lT_U%eyUSHOz3#)GN&j^z=ou@e+Dh76^%39Hc7{v-~JV+Fq+x;om0VCSk5GSkFeQ>D4TM"
    b";Z>g*Z31Dp7?wZ7%f**;&FTW$-t*>wvjy9RJ?H7$3hUw#k5f)FSl+6a6%@SknJl(qUvR)sz=E#rry;gd5bI^pnOh(NKCPJb<WGUL"
    b"rE7X}3eIzOwY7*`<k0a_(!CD@;;m8F0=%z#k85%3Psi2=|A}XVSwedrP9;AlS&4eRBKk<|5B$Xcx5c9<^9T<<__<rrfeAVU&ud1h"
    b"or=Aj+s31I#U2A~G#>(4wBxA*XL#y)i=WHlcrY4+;9;pYG&+}*A4l$k!z3?IkVH+bE2?gN)4F-@u;U2C<`)hKE%CxmAwjbNr?fzM"
    b"ydy-citwrxu%W@%;gMORt<~6XQw?k$D>U^A1rxNYGi|do#Xa3`uUrIuol*x{g#^Pr{FD<kr^BpSD>If4kDbG_(>MLM6%;3@aDF3z"
    b"NpK@CI@YzVa7T5%meW`UilUwKFs^(6ic*PyJ(JuSQb=aJ3`t77<g3_XdFqmN;JP$*VA(GPr=|cx*E=Pat@zdT7IdckqNO*9UF&p+"
    b"gEVQhl#5!m{Wi))01f0K`XxkR6a|2lt(#=`;R+f-IgVuoWY@}nMsBxRC;pe7?Uerv(?-(6j`dF&vdy2Ufy^{iib%vtYS*zgR^BVD"
    b"D@)e7?OkHD+s&k_*?UttU?k4S!>cjN2cI@<sF4|Vorg{1u5a3RngVSuQ4lF3Gs|O|7+QppZCAe!131lzg{sbhoR{oZeY=8GnGbmU"
    b"hWPb>);rIh!C{Ena@Tr6e4hXC0u4-%&z%M{e+vNlvzx^&aCeIZv2UmpUHCKWK5(Jdpw~SXn0Rv1KLc=ZhRkA@s8`iG_oJ<O@aRvi"
    b"H|KA=cyF+rE|>*G{iT1moYL_E{Tc;}ExJUml7fSE8}~uHbf=DNymTAFL*Bt4w=E?D;!SQk<G@?!?+rzF5R-Ak%=1f7tCHM(ma%Cp"
    b"fm%KswL?l@ZDWe5g(fPjY!k;?N7VpMBEG6Om|=n*2XK;i(72;iil<+GS!%rq%CML_JpTbPSg0E>wFS=tu&<EXpl+4)L=Eh>fJC@z"
    b")r^9$Dpc;yeN44c)Pz0?v}>T1@8o{0Q$Hl0dO71eockbJEK&39&wy`xd)d#e2=IomMpJ)_t};NPoC<w^)jFHwUjTt8Bb#1XXfPqJ"
    b"j1V1ArO!rB$ca<|+G!{)QV2>VvA{WhTHJ<c=i_~FZ}`e7v3)|t9Q335OkC&y?VGz1ESvZ(?nmU$@8fVLzyGlGm#SQ(zVT*~ztBp}"
    b"9YYK9!7`fSeT&hEcoz9T(1o0M`d4h1E}hW6gfx2Mjr`4TZx?q{h8M{K?=DV`&*{mtqFXD~!4Gshin7(>1DBSML<yYrG4R?UAOoBa"
    b"F-+npe5_atDF3W`e(t>Q4Td230EXET8GilSKU*W%K-S^;C5v2#Fw=41S@mk8vE?qu_A?M*Kz?yRU_ssCMQ`AMzyjFZa_a3}XRooZ"
    b"mpJc#(>vw@x%IZKmMVUD(SP4_zV07gyo2J+MlJQ`U5|t+XsV$qU7THXkDa5l3pDg>?xmg|_fLEHqS0>YoqC6IU#3&4tJ_uvxL*5x"
    b"ZfylKRhzniyM``9Xyc-&2WSAubpS}P0RCWm`yu!cRA+v8<HNqVuZGdhHc2Se`R#oBD2VC4i7NrHBfL7A-7JInmY|gyttw1D%)NE;"
    b"?yqI*KDJKY^Wz$Q_;DC}0q(Ofsy@TTC9?zPa&U|&pnCG~P{sQj4`_JR3-7k?wnHGK+mnaw`#K0MQQ*hh_Omx%18H@HQ43V}TJ8OD"
    b"bFx$4AMLh%-)(qp&)wf|)%JGx_UmrV-x*CNjfTI!Kk|1bb-z(-w;GeZz0r8GH)-wF?PvOJDnQ(`URd>7qb2^(>;CCc?;BO3-jHRU"
    b"z3C55zU~fs&Y%Y`A|E?G2mCKZHg?{re^)JiH~z8lQyFpiJEThA{iBWSVzpm>cGMkwg=6@<HmWxoHT&6l_q0co@_Bu?(QNLDC(dhr"
    b"Hfh#d@azIlMSRd|jQ2gL_Ie-?)c)LeC(X$S26cJSJEAB1-l*=i>}O|#?&;eeJ(^5LllH#-Y#@qEM(x(_o=sF6kcgJ(WbnS%Y&h>5"
    b"ZD)AV9b6n(p(L{~k^qlYzGvGa4xKhGnzH({F<vvg*g{H6sJ2{8w)XJJv(G;JOm28dZMQtUhaU%ceU5kY03L|#49G_H*|UMajDY~("
    b"MfZNQVU@Z-l5hR3Mzy9<>xWz4pYqv<>X`mX7lGs59-a-)E_54!`+5~P8*!z$O=h-H5PMI2FDvYPW3q>ZItv%YZ9eiA@w5K0Yms;W"
    b"Jo9XU%5h*dy7xfmW_Y|42R8?XgzN!?p>Sfb1EaY>n@2W7z`IzWucX6Z_6Q(sV+-!sox{jpRD=y@xVQz%ij&LS3~r&J4>J~e@wTuN"
    b"0wf$>;7V2R#?rFEyA4A!8$}ZbnqxQ*T^3W|jIH8YJd-q?|LDhu>mm6?D+qOh@FPL-pXLZ#yzI`NV6B8T5g?Q>c&A6h{y*}gZVR3u"
    b"6PJ`~P$_z*igC?v`sYcpy_$NaiZ%Ednpv@-()ppRzE=Z0roLK-uo+<yN5M2$Jh6N;;JYriqEuJpy+>F%csv9Cz?~7phO-8>BeXnm"
    b"gT*c0u|8Q30ord^_4bxj@X+Ma1-Wc>xCrO3X%&PlRnTZ(yN&b!Pa-%dE7subL_-^5U6-*y&=?@kQFlZL0j<wP!~dgNpAxLkU;UY|"
    b"F69m#X}fDcJTmuz_wNC6AoLqpabU`m-+bkn{1(@|2dFot2Xjv^Onr0Q1w8}#;WV82q8{GJW*+k;FW&Da5F?*@>iLe|m<ddl5UuMk"
    b"V-QH4<ZkqUu0-_$dH1oRR7c~#)m^%yET{5HrEY0cMffU}dgDa*&4#a=8kA5_qQO-xwCbU+Wozq8>T80Sa3JFGts@-K&wosaSG*kI"
    b"Ez%3#`7aXEh)5DGXR&f+0J@Wy&`SdrcV^s+vkh~Ei03_dz;C;rw?sN62oO<K1ShC6P(gn>5!ILq3e$>MIT8riRqJb?ofRVgd*4eO"
    b"5GFn#TI7>*SP^mR+r1l1$-5$)5i}aRv<ab|CufTOlJxoKj=Z^*muevHkmVFeADTHbnq6@PQC_`)MIVEJgO+T|nTPf(w|K2qu}Zhr"
    b"mtR`-W*L6&>Y5H&1Dj~(8R+JaA{(EfmI!wA%@XgiBH#1LC8gQe0)bVZJMBh0)m)9{oI5I%J0&<E8x^Zv-n1u|vjF`NkN`sK68ct+"
    b"aA_8=Y`>mSzjI%bel%14puUg=2~Fp2neHqzMF0|%g6ZB_WkQ}e9KM%<-7pHqa0-}qALGvB^D)|-Mq^XU^0{?JhppOZiqx<S$tNka"
    b"27`Ott5zRD9tN4^16n!aQAqZO)?;n^v0lxe5}2(PtyW1OQlm`D9^+Y!rlXvLNgHF+;C;KrW{Tb8%iJ{t?!#QgM!_nY7}d%m)o((q"
    b"MsBAVFX(zYjU008HF9tz2jf~irG@D8N289>1)3yo9|rP=b|7x39>m&xGpk>o8MN+Ch--kDB|+kv<UyceRB;#j>>eWTJoO$t1mnf+"
    b"_LP)%V&%d)UG8YKbeAb9Z*h8>+T~GP*I%LTN_*GP-!*F5yGhfi)=0=Oj9T=Akl?YoTS0D+{%ucmpC$hWO_uO>UU*GS({<ZatJbWr"
    b"Axmyu970k32Gwlm))dwk*{Vp$ADhj>##U9^ZR%DLhr@w+%Z+LxV5Ml*i73#mt0Z#p<1V&JxX+>HW4~N29511HlSWw=gq_ug`LjuV"
    b"t4*>)l0~z2vxOVt1oegSa*px_Ds;I8^dD%D{{TNo98Dt9Q9^sh6-bn`8#mpFYQkUxS|y_cW%6K%DzX>SadqM^yjx`(KSEX-M5PL`"
    b"&63+&EP*^;5gQ2qTr0-!l$=osf+gG%&|-w-0skok;sOiolTR1$e_P69L7D2J@wkVlOL~s8;)#6{#IWISW+@X%kf{<6jk#CW;J&hy"
    b"yoc9Np7qi~Ql}oiw50I2LGzb0#bq1q^XS9nA`ZsL0d9G>!5je}<n+t%Oq+%eXb-uJ$(X$~_Xu4HUdrzdJ+h!MkeC#CWP~NPHWYyR"
    b"3Evpp+?vpF^o1=5ASG<(pSbd?SHRGh6AMH5z?sFnf<4lD^am#)?US}*7L{8BPaIho;4~dr&tpPSoCg4=d!|XDl@%E$XsI<mB4-Fq"
    b"IA*OMGv6qU`j7Jv`HaPFL=Md?3fM7fC6?l>ms<2FT!daY6*35ewr=5cMAiHYlv`g|AY%BWZ9wu=wfY$x&;;Tj7P2Y{Mq_llHuqUs"
    b"sz7iDJ(<!FiOhz?fcw;O&^p9%N+`+D#gEviXl9p|(JE}W?@Ys+4vK2*-n~%2HL8!`(7wAOzL6myePwCHqIcpkJTWUesvSIA<@Zz>"
    b")i#t--=8HT6Zg<!WNdFJhk-|VLWodY)^`QHR_tG0vQ^?ft0rzRQSgLs$)L6b+#DL4gR^JL#a1}k8imW*I2KMgmbliiGh0Z_BJ4MA"
    b"I~ghM#7`Whm>f&=UriPR5OtGYWPD%QPPn7inaP3jPfS%8^O{~aA%!FAusypPB+k21m{lyP6U*VhQ!tgir9H4Kmf0U+M+vm2RH`E("
    b"D)B<Uu=ao~Y=JP6vUC!2Pqh;9VI7rPL#are1)G=LjuK0JgIKA4rzw_Pa@rHC*IbM?Pr33(Ab?tU?n>@V7a%~gxithRT3J;%>zw=B"
    b"7IifqegcAh{reE?55*()r}_j$A|`F-KREJ?aPC}SF=oETtKrcmzP?yX`VqsRs5&_>q2J3n8acRkLc98fHREfAOpp)c?kKPbsdy)D"
    b"WVsLSlj7&NI^N1dkE%U!8IWX?jodqm70^L@L;h6gA(G_|n${$io!%53N2oN9!&ABgVqUmp!c8Yf6cHr_r=(nn6}wli7(`1c_wl);"
    b"U`)&SDYv9K0?;t4FbfVJ2PJMi%b%1|r>DL;>YKhq>RXvBbnu_DHo5FUuHPx>#tmFXI^r#7j(%yybHc8pj?x=3;?S!X6`>{f=dA9A"
    b"me8iVqI9WL81Hs*MHn1kK<My<f;m|v>F(p8{#^nFxfLCnD$fWbi`4(<fxBe2sxMhQSjKH!GjY*jdcP`Ert2u4vS+yiM?`i3hduNM"
    b"6cZ>fqtM3*SjAMp00L9;t2b3^>fVjU?m@AeAv+kBzp#P@2Z-S2VQ2d>JJphT&o;8E(l7_;3hZsX{`OJQ@}^6?oFwd~a6HRkx`6E{"
    b"=A7@@#3V_v2gzfdxE)+X{8Gm_PWWG%J=YEDbZ&OE9HR|hy;`k{`*9(hD<9Pf;R1PJ8k9J5_E51-a&=ebZ)oMSocbkO@Z=d<+oxj1"
    b"@h*zx;hyBA`QAuy{hdy&TCdj45HEHr_Jz8E?PO3zXajJq5{F<sROxZfee|yL`f})WFOT{c2Xc#m3``=#WH}{BY-NSlu^P+&xg~8I"
    b"#qBKV&B+y)Z+`KjZ@T48Nwx`QrvJDUeyU>Ii4#M#q(ast*Hh^?stVDe+$xzj%h?Qu&?!8m_<YhSU#epU{WCjIHXF}f8ZxF&Qz6#*"
    b"s4F!gcO~Pk8IRSNY7)T>Dv{+mlvB8V7wC@3yh1!s%(kk;B7hf0<5aZ_r}RQf>2yg~&gbY0`j7#}km%nGgGJulEQphKKe_t`${{(="
    b"S61@)rFL3E4|4B3l8-t~O>pYz%jA&F)7YnQ?(Z)$WEYQCG-t_HVFL4bX;h%6t8rl!hi*>K=hlEKTirJoy#X9!8f_sc2Sg_@pb{RG"
    b"?qcEJ&4tw|ta%ESH+A92Ay*_J-jXuQha=fr#O6Iw(ReozEYfu6kCGIM5#@KX{y8g{hY-oq3WI=(v^1y)`-F<HFF+DgVeZMYUtb=*"
    b"?OoWFgiJl$qUDVM0vm-nG1VPn{g~bY8(4ho;^l*2g*#aVZ$+si<!9CPKf^K0=LXnXMD9H49`-yxj#VimBvo=w@}dj8Jcz3$GyHsR"
    b"b%jW?eg1UT6cw=sv1aoK_z@3P8_25i6{+yl&jDpbC?pNIAA9bc;uzv-jMl*}8W~XFMR6J6MR0^y^T(7UHs;dRgt=ipgV4kBiAyRy"
    b"kIO=s%&l8mJk9+Q3YS&KL6-=}$;g^|dGy7=1zjm|<FryKiVvgPMM$%aI9}edGnJ3(b4y0dAS1V;=~&6vAzP1a&e7V1g=gSafxty2"
    b"d<@%a49gJ(w7jsl@L`HvpuNBJ#Mf2%9XM0rMPeB*ESeU9_km5_l!-N2ounuuk_Zp6hJzB6>KV3nL)6bj<6?q>3Ud|gp+ceEaAD29"
    b"LFo^=s*(uIOFdo%thk&=-opTuX2)NUEhtr?`&nuAw5oqPp#nfh{rA1W+jKArHH2h&g$6<PFfh!|mLT7;KpWdDhPR%5!%r>|O9*~3"
    b"0b5UQe#=~#^YL1WdVC?k7InTGO#`%Qr!Z8{$5K!iDkOFGWL7^rMfmyLIzQZ2H-_=doyWH!@(5E>^O7}Yyqrvc98%msHt2&@n2up1"
    b"-1{kDAjjY}EwT~gaUiU4m8f3KPyom8z%HZEPAS3Q%4FLQu2a}EQ5Dmi#p;?E9Z$7N2rVG}9hS0Wzai6OVT8*(gp6~TETw)Keqd$c"
    b"B_CT(Qs;S`jJs1z`uUTf2b@VrA;kEv4w~0x@leeJJ<RbY&LUAputKli)H0@b(ISzzQsUl~DUjtXxT=}v`BqmID=un_B^M?Cerpcw"
    b"laEwPti9$I_8$ZT#MGrwKzsU0IH1<XzyV#5*Oo&~saOp`cIUsHoLcJ_<opoM58&8t=xA^k%t1XLYo_|Bl}8s5rEC*-_?t~^(l32T"
    b"8_goch_KjC;UNlVH;FX|g&_ud%(z3Qri)t_P36&b5Jx4^$t119h9+@^BX9HU1iKY$l*}rH)`My=tedhvkjE={l8p<60j6;gNBI_z"
    b"zjZg|E+Ct`sEJv(i_i>a)lR~XZ7h8yv+&9CLbDaOGRj#^{A5=YFR;XzJK9LI)09-rn3fxqj^sZy9~T<<4V6_ZffAz==ai+!wCJZg"
    b"LaXAUGbJ(3Kk4HXk;z1hot$n!fy`W#^d=>ul+F6O{3?`K)DgOx&gn^-Qx$l)jw>yRZ?KDOyKKFLzFGg2;D_`?032IKdd(4LCZb}F"
    b"O<eaV&jXAHDL8Zam&ACAKqu4(Wz5_lgY&_&n&I=By<JHpOjeY4C?Ye5;BU0P3SL_(55yPbr>u0$DjGaFxoM$Tcs@Epsh`M#FU78%"
    b"!yu;^bqAi1qB`+Q(xC9_bP_3tW~ifPYVLLNFhmC+eLOlkE=eYuHl_HgSv4qiu@=~um%qb*D%yf{lCPEGUDnC2bM7|l=szlH_mB?$"
    b"mUo@`u5Z25BXQ&B%>0mC`gjc-p%zarq$=|I!_X{$_St7==;#jYe{v8GP%|RLG5tK`#U#lXp;7o*b_mwZ`b0B&C^2><UXJEbh^k78"
    b"FguIIuS~foS>P#o=iQAvSM;dL?i+X%R_v`iyJF9SIs7Y{)$oZv_SV)oh_Un*l-mLh0Ij+?0x#4uE{U|rhuF7H(nkso3Vo<}?i^h~"
    b"oN&3AFBg0pjX{3Ix8Tl)H=X)k%^*_<rOF!;EigB|(Gt2IF*2dn#b_4<FJ1tP8C`8*jOT;va%vjs%55g2`8yuECdz=h9EhNkxg-`h"
    b"n`<sMD|Bp#D6TrGVX#%l!C(ZAQ}x36Q>m;>_}&QLCLUaJ1t~Cbj^2BW%P?TPHFgM}N5QN_q0|+^z88ZcmD_TTUn3d&hrAr!Cme!)"
    b"H$0`pA#^XC_+Apc*Dl_sA&VY{(|B9lF-;zv;O?dhdy>c%J7&uJ<toN?W~~;+Y8DoMX1<dz%&a9d3T*6J^I(QntfT<ix(UOvh&H^9"
    b"G2qC_DEC@d58wb(QL#!C|G1K*X(=nyw;kx|D`v!L+VID!fXwEy*cX6g=mLuIYGon@-#Q?$p||jX%m4VV)}D0|gvp&SHgt8+x+Y%G"
    b"#woMcG}D`HEk6GHLU>GZegdn6j^KfJi<*wvuYda&)Y1W3Sj(AOW-MM74d1!nV+xA9U>4#fBz2;7&4Kr?c6cw77UPk_MPnHX8%+h;"
    b"2ldu<xf;)55lbWcI}CANFJINJ^@+#uVNIG(;51)Z^~NrT`XZI54m*=}BsJb4l}(b<0Q8yF9Uk`kc3JBvGI<)*s>s-3Q*I4Wk}=(3"
    b"Cx?o}cJ*6XTu{~{FCxZ~1EMTv7&O8`t#8TxvJY+ZWWm5ikRnxCGy>Hth4oeKo!Xv41*3O}4~<OB?9|j8gTS-&ml2#e0w<6tef$Nf"
    b"5`6aoLV{_ChA&fNmib^bDzUz?@lvA`l$8j^ZO$;y9fqx_!q;Yl@#dh>zBX;6Q$xpUf9m8-<(j?$RRLU6vmiI076QGXOE4)11$|Pr"
    b"^d8BF8}%odC9^v+=z1#RIxRvb;<`9?k@J2&u0F3d$VsTA?_jaSvBNYH7)<2D^%51aH%KHvlizv+SYM32!R}15OC3uO!l0i}6eR~$"
    b"mB1m|9OZ@SN`)izFxA^;v4Wy^l0sBC8ugCfq`8Y^XdUracCy2NgejLo&uo2(%TzACnPHIx{&Z}~&T3mT0}RUx7)b@W+|U<VqmIZp"
    b"k=3@)Ylo9ezzlZu)u<#VT*p4|4u?5&A?^_=);Tamk&EcY{AMNbZDzOTPAUkv{7|rPdD|lWn>mz@f|PP>791^b53ul!hMAuPan9eX"
    b")h4z5ow4t?_jg)ub8ph#X^d*4acvKt)OUP$1pJI^3jlBW$Gy|;2}PseI2j_!3+0a!g$BLjUQV2ln_zLf9C3sYH~Jyo+u=ANkv|1#"
    b"!jHFQ6rk;Ugu0FCZp>B%{MY?cEsjWge>ABzy}kCx-P>(?`!#pRA9>@EKdIMRqw(%;ZMU)0Z0^*d)VS4{Ovd||qOUm_?T>fHyKUL)"
    b"f9N0T(MjB$TFq}w{Q6`cCZ;(a`=cFiwBOjDj7NLB^_^C0e`n-1+B?micFo%xxee$<t+ijD08aQd2^GWUBv5N@ui@|1F~QzsuMTzg"
    b"Yopy-yWVW?jcOSG#BJ>E`{Vt|{_cL;ZA}_2*Q<|5tu_GNX?Y{H3|-9b@~!jcxI28O!LRQ%ye9OkzSpkRym6xrJ#Exmb<guBjghyr"
    b"vp;T+VBihEwX@^4_I7rgEvUNdH%5)!y*)J-0&Xg3Lo%YXH*bc$3wpPcdIc->mcsGuwwi6@MW1m_#D$O;**|ekx^Md!1!81_AO{cX"
    b"->K;vUYs3%<s2U#k-m$0qRB&*f(v2HQ_F7D>aDFtt<grd2e1mLFjqYsTohEC)mK*J!K)}1H6DFUA$O8q$Ld&_DiUY4X?jUxmi6`6"
    b"8m$EG+snRl(Ld=8oZ(^j7+*IV&)#14h8K>CRr6K<^oa6P+WvHcWANrnI8bc5;Jpj+FG?pW<$`5{SnquR@Gv;&ImU155wi<>hyoxn"
    b"+XwWkG_ilg9|yI)(NFf(!NFD?7{&(2XQ9X_N@0qrV9GfH3626f#8fUNnH=LmiBgH+^Fz8q1Bsds7Bp!@A%uOOWvH1rkbw)hm@Z2r"
    b"_$sC2iP7S<l)@$>-1K=A+@n+^;88@{*}?@OK01K4zX{*~fIYMY1FK*s*?@2w%rNFD=8JLX^F)a(P8nfIg6CJdZCLPT;&ld<B@eDu"
    b"Jus5jk!Q~1UQ5a+P=~~m^zPZpAXlEmTp+k8W{z0AD7=Z>yE|Xa_8jv~CR45%pcZj7*h_sBG{(FMInV}vo#aESN=|5lLG%ev3i=At"
    b"$O72nkH7d@uh~FUNjCO(zyjLVi@fcL1F23i%y=nH|A3R{ni;1if?qK?C)q!`p-!f<qIe-&(w|j|QNfI?;~y*7Z^z(VjMuB0z?w8M"
    b"9f@ugt-}s(Lsr}v(z?pFQ^cZZA4Lf?eup7auCh*+nwE?9_6YMK!I@wtm{>PGh-c}OeFH?p97Tzkg;LhkwdTu_j9Ms2mycUYg}6&$"
    b"T}7rWGW0c=p(sgxN27pJRc5qH28P&*Stc&NXcZEFRnsRsuXUv@(&td5-QlEc*U5|}9M%Ri28DmmjEOu=w1X&mCCeXl!Viz69P$Or"
    b"A@k`nrrpK6n-I*_NIhN`((RW>%<FyNq*F}qW0j7Q(wGW)0NCabV`6KDZJ(oeDn&__hUTspg{YsM%4lQMfRBC>vF4TlWR+r9R*T3`"
    b"B9(4Na75xsf})|c#-LG@OJgf=;rzXj$2qQ%cA4~!MGQ>~liKn^X7vM~TPZamOco-x2q`q8)NB*>=pd#-BrV1j<s<%?K4<i|N+tq$"
    b"sawjjFd_&u9kEpUDsw>Q(EBvEdc9I`r_&)PQ(BS^EzRn$Q}LnCRxnE+#5f80)2h>nd`XfiYcb6=1=vPI^A^)TnFFPgdr}lp@EpNe"
    b"&ym^55kjTR%2#O}8`h|Qh{-VPj)twUhjWh1T)Ej$yld20Y1_}3RmB9STD;#RxZB8ogpDmQmPrW4u*6J+!sSG!5=7NXy=~#eAmFhU"
    b"=0Gv3|8UWL>s)q0647Jlwb-L#(7PP=j$i`c_A$6AG4>@PY*n~qV-MZ$L?!X8wYTDEFHusF2A8eZnk`YkF6-B8JFT_#$Fl4=sqf2Y"
    b"{<``N*?*LXMg5k129k8GT-F@jO&5N#V0c{w?4svReRBLjBxKD`C%tzol<3ZxdgD$?WYit{mvcWVp_#8}EjfP3L)IWT=BuP>c%S?*"
    b"3&}269n~AN01XJ<3XHqJpJYlNcUt9~qC9q}p#3t7aef8|uW|6;p&XB6bigm&xsTAtPP0+Yt#Lyp=}9m=a}Y5QaDV2&2AJiS;_ZqX"
    b"8qr^~xk#0Gh*m>T76(NDxPVmJttf~a5(Ai~ivTy!w}!{PVWZYQv@Xa*s9rzdER$Q5Nluu|03x~+fE<%f;?a*=pVLhy=XjFRoSh}m"
    b"p|*s%1}NxIgAu*fs*teHzv}dEXS|vhr(IKbv8X4&G#UhSFYN(DqedzdU)dM$&v$`B*w<B+vg8V*Xi+E2$Vi!fJfB;K-HUd+-UNA="
    b"j~v9Cx65Gcqaio)NHb2<0|)#EWGiC2OSaw}o%F4HC>Cxo8$NYhZ2O&k`Xy##w`Tlm=)b%={i?4TaG!d=@p!4~d^&YR^rEZUHAsK$"
    b"?0at+5#uU7-Hex`W&Gq|6wqn*J)D%|@WHur;|~tZr)op$)>Xmj^3KKUs!XYb46>0t&<!V^2Z9*Vc*w^a_gWq~Gi#;FrxgtOn_Pvi"
    b"04VIu<FHZrmmRBF%UO*aGNI~YZh*K%*ANC>Oa`hu1Mny{>ojh;Q%{FtAtK1u=b6$llWDT49WUe@?=a;P?S1f{H25L}8j2ivGcq^?"
    b"zT~Jktls#G5|-2_kwb;CgD>t6%8!(##mVr^=T#=mxsi%;$YiRraNkOzWoflJa=#oix@J(n^em2UEV2+;BHg6kh6z++7r`+mK!YL^"
    b"U#7w2AdGSDP*>$^3Obf5vkrhcQ#xvEy~ynz)>qhW&Tes|0zdLrWFF2jEmO)NLNAFkh@_{UEx{(hC7VmylHaOTGOg>_jMOTQ1R^UR"
    b"KH3LapGXnqCvh^}!bVW}uF2j+!bucEt=#=xI95SaG{yv}pqvHXj6Aegd4y75oIE-z*9ITuOuR{wO9mN7$|-|M)_3yj7Eo-=oWUnm"
    b"+C!geOKv3F9$g-fDNSRhf3IFy4a(O@Ds*hQjL({>G%zxfm^29`%?r#tM}g%;9%UR@3FFh_YLv^GGbTQyH5Sg8rUpmB!FlDCgkJ>{"
    b"D+kq49-oaJa~{<^{W%>Vc9U7g5AA9Ne#LSZ1I!@WORL^$n{<Omz5z1Pn5p!&1WgjHbB9LnrMz-Qo6Droat}jg736t~6JcurQZ)rG"
    b"5T~j(wqUBWTRWROlhX3AXzE6b<y@d{5@njs@NEp=Cep>lC>5X~G@7SqkXXCou_Zl)<EdJ`h{Cc6r3B5cH}%~}=(Z$CbRewiXs7}*"
    b"v4~r5GCCSNE+M`tzP->LO%ESt)>+kd-P7Bq$ey)!g=5SUn_1th?GU@!%HuZE0!}J`)-<QZ#-7$9J>2oqqg4P!wEKEt(;2~MlOEK}"
    b"9%N%X7j>o9F4&ZY7-t;Ysu!z<mmWU>N<B-DlxJ>be-xoE1hc_tOdewWZ~$NOyS_p2t&EJC1tN}*R6pq?NgX6ByIE^(vXXgYPbWRY"
    b"4{I(d*v}gjjxlOi62~=B(X;AAc0?JG8X>FG@IMVU#>G{^!O(0+Ab$ZhzKJKnRzj<`fU2$_$5a(W;m|>asV~`Vy4B;j4;_M-fY43t"
    b"6;zJZwMNVrA53n{Ry#J)YFl)wBjmS9fH_9Um}qcz(L2Osv(9n%;_#hwc6$7+U0!pTa8S+yCQ-&h6Y<0HBdU<BgR)g#6iG>Xo^zRX"
    b"D=TACL(Sz(2CGe$m=ds1hs{9s8M_K2SW2PQMRG4<_A7@MPQyqOO!i7$xxureO$LT`1LBe@PIShppy?QMnS1t9%=njyRLR#ko9#>y"
    b"d@j9p%m|ISdq;F533!9U&D@z7K|^zHRMM)_tvuu?LXgCrU4{%+86(tGsvDwo*m>RoKtHR<-tbk0Hh)(lz@$0Nz~I@i#THZF#Ja(I"
    b"M@2$55Ke#bQvS-KnRYTK3u@Lit$=>x>SD;j^~);ehG4y3#?_UCfvE!hTM!;86B>yJsB$9^BT}oG6UW@(-a5VxS>Gfk4R&HhyF!Z9"
    b"8^XuwnSa&clJym>ONlynHj*yz#j^0t!eo-@2_`7Sg0h$|9zxcU;@ZR%g%6OKGr5Sfzq)cnctw(#x`tP)WiU(;rUIhG!>gsM@uXmO"
    b"flZLECrqL(m(v4?v5KtgM!tI-ahk5NRH{OFDxn?iu#0vKk9aRVV*KQ(TN9Cv`^E_jCi!(GbHFgR5Qfeatbm_p!18#djFLC$TXgR%"
    b"n~hQmpK|*q0c1Ls137o28@C@B9K+0`({O`La~qI)e;QWsYan(?`nED{v_&pX<fXydLqTj-keSRGWFWTO7pN4=><he^%;@s6>PM|("
    b"|AdC|q_1funwC<+4TzR<{FnuRKT7~<bxht$aGi~q%(Yx4Pu!<+mPmB$?4**eNwS?A!DQA{o(qaKy*%xooFDg2dZ!nF736(MW~Lf%"
    b"ns<<iu)oPk_B=KYvf?h4Y(ix_VODr76iH>}XgMsZ;I!pIscBW?CCDz(Q(9%7!Dv~ooGNl<(-}s#OF!CZY7~XjsUO(~7%XVvPn{co"
    b"=0}0&upNQJM;>K<m;gFBi*UYrG3>`+PEmgmWMYvlEPx&6ZTQ`ed_fTlh~+#W>HR0w0B20(o|CuqwKgCfeNz?_aF&%)!C%F66<_4v"
    b"`3sj*_`Wc1^^H3ojH`u_xb!O=$#`R2T;ab*Azby_aroJ8Z7P2xC@1q4^PN0_(vC0fD&Mpt#|W=tG;}*;r|czdky9mQg^<0plM|&G"
    b"qU4!9Xf_YB-78yJ<Ji}l;e-5APRX?tt{`isV-{kAAz?BoTS^rnCt1g*FdJi~L{MuV#14gPAm{8<>H@jpwBYS%WQ5Ag&CKW1$VsRo"
    b"p(2_fib%ml67)Y?tbj6u#%;*nrwsK|5j~Uc8z7R$FO%@{IrbvD?Tg5_CuWKx3(h@5-8&=$BrjUj_%gLu9m*iNu>TG(2FJsTp}9cl"
    b"vx`<t2ER#6948$Do^o8<Z61)hUK~9H{IHUDO_f>sj3Q913guF1rPoT~yd0?-qn-c)^*)kp;HFKd<H%5AQH2Vpsj;+^1H#y`$(T##"
    b"A=2ZfNiDrHArpq1?EHo<!DN5dy*w(U%o~`t8MEhz^ceoQlQXqNtx!k#BC(^;O1l}6M1y{y=a(L=GF3xRmV%b}W}e#X*zfy;i_7k@"
    b"(|zAPK06hTDW_)_&f&L*$33Tecz8MJUi1nlM@!e)km)*;-lR<kilCrj14;D~Tqn7@MmQ;xg+eo%JAbwm7uP8WVLXPqvq^9RB%_tp"
    b"tf`X_F_jz;HBXlkVhqNOEIi#P24siQu&ct{28C(I*HvKJW+gis*%adtOC^|}Iz>}9-KN70*5pJcMqccf7`^qGHYDvd&m7YF7)*nT"
    b"RH%YOC_W8uIQ4uf$wHslQ4Ub`g!)SKE0|9;2XAC#a3W%kvWdDLpp%#=h$9m`Rtt0dtTO2n@~Gq8x>4j$;#4*#T5@g{b?|s?uiD_O"
    b"MohjJ?v0>D@U4PTf}=RatGG85O2@VH^a|?HEp&n|)se|3D9kqCb7au$jD|xCW`Kn#Y-L8wGTM++3GFPSDcUU0aT%)1*$+#!ctJ3x"
    b"S~W>~UPXUWvXw7MFnQNuG-Xvd=aN!lJ5W=O$Cyx>0}d*zM^wPmJr`TbTA}L1_s3LMdGu4(apqv>Q(%v63TCd&&79ILb8rD>xu|U&"
    b"$78xlD2X;`2xR!v;Xoc1XL2az&jv136fWl_*f<qwz%H;!OAU<f;=*CofyqzyH&23C)BGk<WvS<Rmg1+F)H@X$!CfxGD2PA)!d_4q"
    b"nA(r-{biJR3`p?8<6HBfJxCL{jK{7)D)20PEnRtED!4MT4u?^m26vcMz66s{vFJxfr$Azi;`B=}RXnH;_%ByyN3po`qkRdZ+UkPj"
    b"M1qZQtlAp+Gw*i0hCxRXo%&B2NlgKVpG059Z>De*h-Qb#EztLQIMa1H6Orz~+)vSz!(qtsxRr6y%f{}4C&`p+b82oY)Qrp*#7$-4"
    b"<<?&nRG#`<MV%zAINsLS!lQZ%Gr=$7Dmz{;VM0+jg&9R3Y}{et=zEGinqNRq_mfe3>4V7Y!o$Nu6=ez!Su)X_@w=QG>C7AzosXI$"
    b"n7w_+F5{Dj?fd!`iqn3)ZJUe0Rb$wrca%(({m*SFMaqtE;Mg?q$3Y}49&XXkM{G0^nnmtIjgX7!qgZlcVd+GsT|q~&-c!8k5jDzq"
    b"@q>jn@#p;b%k<+fc+A~UeqMHpx(}zzyI|%oA1y$2biv|%ne@}o`Y?*tjkK4Fb(54`Y~ZPX<9cWXX43r>5im$bh2rb<Pmg-v2wGrJ"
    b"=_`{q0T)#w1VZhj#3a!wQd5`L)2vj!mYtW~<~0jZQNtZ)<^B2K>@8lKu=f_4yv&H>|H6_~9DThcp(So>3j882I^~t|r%zRRaPblo"
    b"SLZkg#Boq4iNoo=4=f3nki?jORVh;s+QxDqCVB>PGxWAp&QN91#<n7SYE?v#XHgEj02}WPGk)Y3=E+e970^q-5mg|45D@`ebG$Lv"
    b"#N2511o)&g$k~v!#R7SLjs=y;*HNn@qr1p>NX19L8f3x&$nhjP7~!eO{*rcG1#L;S1OHFzus5fug8q+d4u1L5S|pntPW%}rGLM+H"
    b"j41+?y9BC+Oahu;C|dNn2+V~}j_h#12rZYRYgy8>D-JD;+J(xKCoO7dOySg2z%7arY))XuswZZB+89$oQta!E{oq6d3t)A)->Eo9"
    b"K+K|#zwi^_cSxa^(6dQ69TU5mM*_4G)w>V4+jwuq(is`Ir4xS8qy@aU>qw~E3Dd(9+g*frfoEav5UFjRaimSvYSlUlX>Q;YzE|Oj"
    b")Fu?pp(3as0>UQrXCVhpn~W>;I*i;139l>)1Bvl_30mx6XnXE!xkBM2(P_9U+uG7RiK~mdxtKB|&O7l<VO*VziB-Z@?FT82n&;6("
    b"Buq>;SMp{8r_gQ67#g9*PcyFsuW=efonZ<wn+&n|B{fP8)ekEm%F$syeKO=Ps7H)}ps1>DN_v4}OQd!mv=WAlAR0<&&@+rBNgl-h"
    b"Y-x>rO#Dmv(2%v+BEtksbD}4?B{!Ib9|@~?5J@l_+ZPy<^6cVW|MV?zv=L`j173{Gn_wr3xS<PQ=9wU)DUoIkKrLn3DiG4E0PAed"
    b"3BhU4x#YJ)hZOKXC^RcETIG4;T|~nmg-(@DfnI6qjxa(cNJ4Pf(#=k+*mE{fwxJF(YkEmhP@E;F1{A&}tWeNsrS?$30M^KlQs7E@"
    b"9TiEWE5UL==QJdKnn2>;0E_^f^iD6Gw}Z3GbM&ITqN*kPJ>AC#l*`zIs#gj>dh+G*`5WX+>E_;<&Pg!u0>gxV&nEP9f9K@gU-3&*"
    b"eyO*`mwo)JX`N1yXC!e^0v6Jv09~t~X?R8N#<%CA^T;|3r^C666`tm!dE|H)t`=Z<RjXaAtM9wDebvEKv%)-w+QbVXZmqGi1NaT^"
    b"-)iq~Qtx#*ueEZc95@5(2Dm3~MSRNx^HvqRNf+Z*<m=HYD2E`e&$SMD_}fvx8+-6yW6zw=<Kz-uzfhNpdDw2@pCKM-5h1z_a}S$("
    b"`(*eH{yOaq@z2|fei#3~KOEZSYtcl>9zqAExc$QUqMF92)?RInC&7G5C~xyuc&a1S(Zzd$+Zz)6^WnK|4xo#n2&@JL^@06NFth=j"
    b"%~C6`x-`GV3qmL&zofAZ3cst$4!U$3YTqXPZK5Y5nqTPS1=^iE*6s|Me+y~5M0NZww@{<1_DW6eo~HPM14;FYz$`-S7M$<2bik#;"
    b"dEvmr0_1qlm2NS0BpiRVi>V6>@e`dd8|YtXG_`epd~BUZ{?=jW#)MUK6m`T8yadUwfhRyx1%4IQ!Pz-Fw6NA|OtodZW6vQEhX?%i"
    b"F1WeHzb7DEG6Eil^x|^5h+IrrpF#+Vdyzn!%x~Nra0o<OxHF2vo4a(4R&BoB*xQ>+vS`om9DGRl2*(u6>5@Rg8ZaK>x2F2mQr~ve"
    b"xAtSI*Ui1we7jYv8Li;MwXK+NVEY8yJG<>bhl3CE;aH<^l-FZ=o}v_7;Z72Zh9kee<?DK@b<o70JM{)SuoDvRwba)}O@0N|mA+=-"
    b"H#PXp4E%cgVE>P6@8TQP*5XmMMb5i}x3AUrZx2U@QL9B{@aTO%1%!&cI~w54!wnIL@m=8Dj-x^nBrCliq$=G<=}H=1@mvx_a}iX&"
    b"q%$y{s-Xx->Uhpj!f6$mI=XHZRpF=Dp*z{Kw@;%ez~J~%RTSqZg5abM7OVk`;%zvV-BLeJmeWNrm*H;cd|8et{stMsXTabMwg4i("
    b"z5|x<uNb6;qPD#UP7$Ed_jfPpz&KpS3)GrrfVoqOO^)oNfXPn^=blIz#mUZ0JQ=`Q!Z;4(Ir&Y_{MOqDLy6&cKE}@9pQIMyHRX4)"
    b"U><L77c-jJ5j}GFQO<JoR4p%@hLKi9{eBHn!Uz7c<Sm4EhcquwF8v+&yc8~KjER%_*2j|+zkPj+wm;ew7$L>ev+!m)om#M&fXP@A"
    b"wW7G2i^o+vfDi3=K&6?K-2#DbtgJz;ydQphdT5QFFv7QL={|OnCq<|J5l1Xw-~9I&9R))G(lh5i@YLy_jJdlU2O;h^lqAw)J_2zu"
    b"7K{WPSxeUbXkBQeDf95bom=PtyDb-%s>Sel)xb}}S*QpVD&bZQ6Ax-UOeMSM;vjUEv859ge}TIo&Lt{mL(Btbhw)fz4;O*9E8S40"
    b">G$E0_4-&|7!V2f#*X$=0BOd|=g^-f{7In(kgKte&L|*>%$H)G7NMhlN!FBoN@=4(w=^hS6f4krJr*OxG7&yWl~P(Gwt*m&B3m<&"
    b"xKZB&ry%{jMG2_;+A5Jrls_$}XYC{aU~qa6PdvwrsZ3aKzb>H%@?<$AjbStj-H7IQ0JucW59eg7lEDE?d^Q7GO@-7<bl=xiYu)!v"
    b"^?isj;HM%OdJ09}x_5W3bsxk_GU%{x@VCJKbV(2elY&za&8D#|d0l>X{p{IM?@jme_`*3nJAKoCi}rj3K$8y-uy`V+9iU%~khl)4"
    b"I*KGhzLLL2+AjtsBqylat|$RX{2Cd*41q@np?GcXj?OI~SXfhMh2aTyB;j)bl7OSJruZ;n1=TNN+0-v$yprmYr{VX>(Zjz@x_@BF"
    b"&TE_aKt-x%a>EsIlO~NwwBw;NuHg4)KPjt(cW|Vg__Jk!HDWrPgfRFJck||&rwj&24V)W$##=@)X_HeyK`;}9qrFsJio%CDYh%h6"
    b"A*GwE+O<epLrNvePo-%!u9XWX_sFntO|~p;ZP;*kR~Wq&zc4ubmV$VdK)Z(0*P1;n;1a5PGo6J2s89$vn5?x7JiXFq=Q-VR;p4K_"
    b"z+HGRZQe#tn>Aogc}f5I5`pL~B@L0{N`@K1$w=A)#;bz&52TR_=aixii>LxBt_fp{3<#pK2x-G6O(KA}nu%`U51=T*u$3}hky?$H"
    b"3yaT;mqJY@?3K}^dSGiIQ}|#=FGnsy<a)ZWSK3Lpe@X}dBrk&pJeSup$pe0bqK!~TOohUX%oG$M7GgC4f@Q*cd}$oXD?@9N3>4M<"
    b"(Qg=L&c4$Il`Sea^~ypy`&%1t$wpmy-b|{2mp^eP(Z~gNE=Fg-OCpvYau-xnhf<Zsb!w-$V~Q<V&#Y6)rkS_3Rl$gxIm@E03py{Y"
    b"U6y<=$zmd!o#^y3=8fDiKQ&_KsNRaP=g^nUcZ}&I?W|q955a6~D!KDW3bc;}*DkNwy71{=ON?~rL~Tsi5)4O)GN>kzD^)ma>!IuG"
    b"0Rk4!1$`IHN?7jBeIy;fY>Db&T$8kYI*;ZGMv@KRl^fcKnBM;YXF6LPM3|LqKEEsRw;2rCo7_}5z??r$Y#~q1j(W#iWDJQcttEMH"
    b"^zRv47ro(yb>6)Is(&i8r$;`<o0RN42Vav`kq@vM6doQ0pa$Dq3u`mcGTuEyPuSj&IVLhJYGgQ%k$v9&ZU&$b(s#4Q&dzr;n~($D"
    b"XdhtJZsEVCG}$9g3@rpC@I)pMn24T%dVxfLgAs1T#7Zqqs-V!;$Q(xT2jjieMu_*s=j#O&<InGzz1IsQ3_q6`xe-PDDK%OoO7cG#"
    b"k4}5Qzkx|@G;8z^{id1UsaP#tkAWX3O10p>dIGA6Md>I0YVW9qTAZq-A^pyTF@s88m0p3nd-Bn^3!|s|z<<#0Vdr72@HV~;CUk`@"
    b"(9+u8wwm+?dBLY7lE3a<j;|h*R}ZP%R5D}{%by7^L<m)}Za8Hs&g<19HrlG?W=7?_QBRmQYM%`WN{>K_S~ZT=g4w1l+0jxH=BK`&"
    b"2@IHR7I3$s{>f_=!|QXaEsmBVoRuHpQKQjV3%|ivPFirkR0EG3D*=Pd02*jx*n>{hoBIVrFq_#U+-c)Kt-MjdjEPY+n_?9EY83UH"
    b"g%R~ikK5b(u(O}|58=r6cDww%VBlu2+N89@fA(s*#q%9wvw-R_gBS?1-Z0mQBAaL!mJ@plalg^rp}_#ch%uBA(e`j)^o1gWF(X}X"
    b"WRVm=;30uMxnJ3S&a5PZfYvd7;|^`C`hEr4R=*pKCTwhYYHeAMWusiyx0I0PIc^Aw;6(`Y9I&ilkEMsuXr&`><wkNz`dufjAdsMT"
    b"ZeQRS5V*D9PWENGcP;w4c0ZPo>JjEQc5^(R(LKD`!UVERu8_td^hS1jA>Z~WaXfyc^cvK?{hA^q>-TS|fgP&vG1=xVfoOxR?g5Av"
    b"V+~MjoFGKedj2fI7El{b#JOs=Wk>dMyz5i_Xz$|Y#w=ZX&5RE;onl!K6BjLuuy#${YyvfE?v<~oe3r_BSd1eE)Z4Nm#6kf85j2N7"
    b"-e|>d))yaX#Yd})lbI`?yV)_J28ii4EW<uP;exrF7FkQ8?GcotiriLqfo}BDH|t7|^wOhMr4b2{x54Fp$`6jG7Kvx3)ULt65PE&5"
    b"qIe#hu6jM&lLSGc^n~&_QjbRKrXAU(Y#+T_cQ*6U%9FNs=6$%hC0n}sUPA&Qa?G0p&{lui5QMh1m$y%3Q-4BQMyrS;;|2;4%dAyD"
    b"pw+zjv|5b==0aB0y1TyuhUvN@zPzj_UmFy)ffvK5gB%v1Jx|#h_E}hyv3Bw``Yc@bON$THiw{K})1MHmd=V_Beo5t;`SoxAES;P8"
    b"$Xrnf4P*j_FGZ3*jI_iNOzgBk<cD|uB6=#>K&oqx`#ZIC2|!|$Rp9(U_GE9jmMh3DBfm7d=^S+jU!~sjwG(;<m+TjBLb~O^3!9tJ"
    b"w=OYVX1$h?4d+W(h?Kv%7O}sSu0Ymq9i<CS&zcmCazm1%sj&)=Tkt;daE^($4*%-U*pJL8s^&j8V7YQPWyio3C0LfvDM5L*zYn}("
    b"7^(zY<mQ%1%=||_u>QV-3B>Y+Vsx$abEM)0Pyw8ZAC~^oul@!9O;3h14R4&=AV#ZLG|anBzjosV+j!@9QuwB`@+Idzf`@?s5Fbs7"
    b"^B2#-G~Hw8W*MZrH-b5KFq5tQ>MQ^096h<ev_;Srhx99eu^szmdOKirxzG!t-q$A%i1xjUp7VA8^yutsS$pgQy$_#K_1p<6INLJF"
    b"uQOlX%^er7YH|zKlalD(o1R-hK8LW{!AmW7nwfmQ1$6Fmc7qdP`e&>;_QUi`bnCGDr*F>inoN=z_Ltxk#N&^@+<|=h@fYh0>-_Mw"
    b"<pt<=eqg;07L(=dktop@6#EF@K(Pbs{POr5_AonRzdT9LsL|x>v+m%?IUk&%$3W+KY`ytf{{?V6(x<!kzJJs^J?wQz#X|A%pk?pL"
    b"oBA;(0{Zw%6rdUaQ>x5n%b1d@8t^L`^fXDKUVYsioMNvy4USB=OjcQlKrl8O=;_(1)%)h-&xe;6-PgxGVGPdxIbTSpBMgCu$x<ar"
    b"o(3>C?o!e0m9rx1h#*u4K=Y3*m01H8NM+tQ@1G^nq&dii$|}-t99kkp$TsRCFhPlh2}(r1kqqTGx&XCnB5ML({w`+$?0p*IfhE!r"
    b"bTEQv#kzPm+->eO;a3BGogbdm_uBZb<w74Qjz9kJU~2H1eR$rth8MdvVC&=Mi0-vl^g`WoPeae0TH(?XzDP^odUtVgJ_M+=GWWRp"
    b"6P)9@8)0hliuJvF=LRwRRU4jLInC_As1VabG;>@)@dXYSfWK+Oo0I*otovFO<UA0Fz6wHkeuste#{ABm{jhY=d0{jS`J1iBeIP}#"
    b"&``5G0vh^1E=0s1<nJdpo!5i@+jkcg>%qqh)Q&yF6j^w6{o=(382?S2y+{NW<CtLUP&*77PG)|3Wshz!d<Zl#xhal2Gl65eV;s`h"
    b"IoX}E)(vfBqvc`|&eB6ehNS|lG@asA0(IrQdkXvYwKmY)(Y$7O=5Pc!4msK}z>aR#j?3bM9;=`x7$Df6H`_byHiZYGcX%MmcMrE~"
    b"VkJfXH1H=Kw6s9BW;E`=^0BhGW20wzV^!_!EaU3iBfPjrhYolA*g^3DzC3mI&8e2BT8e*UA6oPm`A~g>DnNM`l4i}gU=>rBqvzAK"
    b"W24CuHQ8v1CQGQW+1Cgo&Atwtq2z$4k_;VvCptD73#GT5*b8D!<!NK1s<mRt9U!KIVY$Ff<J3N^0rk3jdT3D`i{7yXjPSo%bXL9Y"
    b"U%a_I{f5pcV3(DHw&bB7aSrzLSM22SqIa}Gcjhpe1ycmLHfs2dJvq^+2cU`GHLL6M#s(DH#Hw8m1;wVY@c{bEW%s!MrvLG0>!f?}"
    b"@#jImcWkFyh23#B=$^jq<qR>4jQeV|Vz>eWsT*Mk8!sQxXnV^cN?fXI8Hq&Y)yUUQudpC5qB8XD|M@@v>wmJW!*^%>VSk|3QgUIi"
    b"G9fx&;5kvwV4`S^H7e<&Kikx=|HpsQu%&lu9rxd!rki5_%9U;Ht#1lb7E(+kt90Buyto|n%BglFi@$M8#3<@ZrCO7#l`6Xm@O~!H"
    b"6tSV6JG*ydZsd@@m*@qY8NqmQ+iBF%!JiH@R9`7HDW;Cb=N4*CvG(E?xZxQF%}dLndOr#W(5x7dUbKoF;wTGABsC0y^}^asypiDl"
    b"2y+KO6gC_~<`XU#h%vB3cSenN6McQeWaajdQN`+*m?LJ{K0o`qH?Yp$yph<l2ybqtK1&Io&_$vc?VV<`)yRlGS~u3w_Q?a2WYt|k"
    b"pcS5XFApzI^<9f+pFw0d>vTecF~Fod7h%(yjWmA99%ZSkK#mN>Nq6~8|L|QOCi(DPckuS(&rokqbh%szbVnnaz~63gGDE3+%Gj32"
    b"a(e|Kf!b&a4GgN#0sWicQBy<&bA^+yH)%D*LDAT2)pz#o)#S2~ZW<%m`?;&louR|{<Ifkp{^^BS=Ye*V76My`VyKuYZdDxnD4z-G"
    b">3{^aqmMtIbO!@kKG?*39u`3^nuvNDx$vHQMQ6HmKl=E8qlzkKb5=41&_xUG4I@(#=sdnal^qA}%`A);ffsLpWLoJp$OfymTZC*H"
    b"6r@1i%V7`LszL7@X1tf8LpY~%cZnHBHpaC=EKfH)#C4VpqR9zo8N){Z_~s~_qTV1`ru;oyJQ=+2fqcvn=47js3Hr&oi|+kq<BxB%"
    b"_s#j);KI5Xbdx6iM|4rArKDiCzo*r)KU&`8Zkg2L9(FKQAVwFj)x@T*>GAyH;;o~#v5Kc&F$=E;z3x{aJ1E@pdH9J!_!H(}Cp`yR"
    b";LLl;Ob-{BaOb@nv9VUiPIpwRM7emmS`WXPok!UKzy=s&u#?kX`g~>Hqb_l&=GL2(ja*Ylz_k0(LKB~b_`bS_pM)2g%BZL<*{=qq"
    b"7x<E_7b%VxMb17bT9#5-qm7;~wAky&A{W#t;wU7CGQfP)H*nmDl$4wr1&&Z}ieY9Yqn#Yd2<zs|)|#$lq?koG*L#3a@_2nHmP7oX"
    b"^4WaF4b5R&eEj(k&Q0sIcV@kX|AemwqE4>ZzFq}DP`kY$TDDmq|98An6MMaN(6rhuddTk7`^7w03OL8)*F_RF6ZS}Wl`+z{Q6DPA"
    b"6KG{E=b0mppnM~r8v3PHZD+roQSY)@pP@xyL@`%5Jzd77hz3YVDI78f(E-kH33ry!mKb$VSMAQ=h{k$oqSg}i87q(u)auBeC~;*a"
    b"IHWpcYqF=b69P+cd5Q1gh2_)CI_j|zBtJyO_R%GAZT-{t{R?E%)-8rE0f;`28<Sm%v?#P1hj2`UQ#WRoU1~Kpos?F)C8h;&L(R*6"
    b"z0s(znimn})N|<uG<U(&Y_%{aF3*=H$^ACTQVFK!)MTfkV2|@IvGGXx_=|69z@_;rF6I{?t3<&a<ypl6;^KvqN#F(kbPDwX&fGG)"
    b"4;CMPsahA28;DyGyg}I}|HT7}Yxu*`oszb`S}<nCsaGtt@CL?55l2nvgEh)%<|IwqtEgb8YP^d8<EikdJ2^9egFLXBdo3bK?G{kX"
    b"1u*a1I+a4L@kC&+z3F<{^_}W&vt@mF_g8?nvtMo3EcjaDNW|r0jz;fsRtK4s4aWW^XHcS@la#Qj+rA)}Jjs@KfS%AumBe7mbN2?L"
    b"Fmq<9TnvjT@wA=Y?Jyg7DfI5+KVS4#ohaG$O`pOP#XULisX@WlG}?__*48&FN`)UUXCKI`LkM_sW@-jZ^Sn%7A$eoR<yKio3lHR`"
    b"&fS3Zrl#&UI=2pyCRlhEXxs>WE)5+BYmm~J<*9FLl;~Jy^dGqYqs=Y>1ah79PA`YzhE`(N*`;-IcJ%ST920WYH%6{T9;Zr?rKdqG"
    b"xV>ZeHVPj_^MaXB+;qKOA2-GZH@y+Dh{@r^U?>`m_U_I;OC<14zp(mzLZ1x}jy$ERyu>nZwl)HngCA(<&ev-3;t3<H1F_#U`3MV}"
    b"JVuOXo<~m960By~3u_74;wW5#jI_lUj$8G_4undM>8&@-nqg!By%I<;q+WlS0+a{B#Mxi}^Z#o7`k()+HFNKSn<a=W;$X4lSsX6!"
    b"qW~k*QCK<R7E}Ci7J12JwBV>$?fx&&?*E3q`EU$t?SA~(yLIPyDU0!j<<oQP4zIf9&o?{bu3SB6;}!X;zG-I_+VQx+4XwXRQW8_b"
    b"tk>H*eHM_`+-jmzfqn^KR4YEe$ehV{jblYt&6BQV`9cw^UBrHgig+0WJo0Jx*gE?4Z~xMTFW(MV60Q|;me6i!uzR$>d`xAJeNE|j"
    b";K>TjMq1p0(&TXR33Ef`KWW<{KsX(4d_iz8kaw1la+DVK=ib<_`<qe20?kI65HfY#0A7|D?w1wT?lad48zH2a38eJy*yA9kd=Tcu"
    b"f)o+TE9D`5AGwh>ZfOgVnxiUt3FScAkfBRK+gvG83?s1=ed4ajt|xtq{Y7#8g?r;9Fr=}LasIjc-tKs^VjL+L!oW*|k$WLf44^j{"
    b"oDEC}gACVRT>b1Tv+hN&t8J4B=FZqeZ^Z@IYw~mMx|!xM0E}f)Z8WyJmq&t>pP;o9FjC^@o8yoF<?tOyMcY>I^kVSwXVmw9{Q2-*"
    b"_k6wJ_Gv01*&|E_^u9M3_RmgN-nVJyF=)!g6GdJH800gKlN1Hi(gMQ^cF<VcM>DzVEPTK;UyEphKTG!WcL&c;4xSJ7-l6HQef1;N"
    b"{ps4e`jNoHw;x3VKYcf|(}PKjU}fqz&EHl80?!mhcS$tv%W<eqnbl^VU2Qe7;`Ii*P>>yATULy-OdBygC=n|$tr}?wX1>S=YN=$_"
    b"M*Xq>NY%IM9v}dR)3>X3*>IJ|$xx8Kw03s#hOdFebaHS^1IkilwB4O*o&}>U9s53yU=#Y3CCCc7IRB6%EzcbP5zRXTW%vfaF|e2L"
    b"fCljiFG{dv+H08%4i));<5<A4-d>_w<VOLh>NpsI*l~V>X9V*n!=5l>37oPBqc~cyFi2UH7rZoxCl?N&S1T+jP-UY{jA1Y#4gqRn"
    b"b6r(p_E2x`?6*8Szgx;GVwDv_(lbMMc3K4UQ*~=ByY02>JB`9_<{L}s7uo4v(vA4=48+rm-YHVHBG~5D`6fLEzK52>*jDHsu0uEX"
    b"6<(ZBZ!sFgyR$*kD^)DXJr9Mex9)U-S?%L+wgS@Y<Fmh9g3L`9crv}Ef-(2<flF5mmEbew6w$$0XLq5!qG7z@KeLA4o?g6zsq6pc"
    b"vR5#W4cbC8iMbms0w9npnnZgGVG4ZS9bEK#$7m#W2;BSdx3?W*`Zr9hxuRi8YS=xz=)Xx&2&XqM)0V&~s?t-25Z$+Hre{U#z2i6A"
    b"?|R=*9I;j7HOCepiR%q792JNEtN!WHa8)~}78w`lu+!eIMg_yr16UON-Mzec2TTjuNTyEd#NH#lQ<3X2Oi0kfOEr~ste9X(T44%+"
    b"MbKACBi6YEQUp7|oK!JpjS?q{tzBc=Dc9S(7`^0dwZ{aX_IzyIkjtm+0+Asj+NP`|KhTUK&e9wk=k$NRu(W_aDVlI~(B8SW3J3<R"
    b"To$Op9xG>$$k0dv3Cc$G%te1{31Nmv8iZ4BWuK(FT`iWdTj8Zbno|@8XCn%wli!Z%sAQm_$W)gtF^~NFAY6(}fVnPQIm}{Su}&ry"
    b"54yh#@Wr{sjj<ApFLK78`vSeyvaKdS9}0F~+C~tTF?A_|pA~tzWe+OZj#hHIC@0|)yQvI=&w<(;e*F2UM}}_7+ByeeF+=5M{*9`N"
    b"=Agp<DH9;1oFId=Z@Awn2rUt;FA`_adGzrY@8d6Hym$lZvv8M@;r^1HKZ)7-j)JQ(Bp>BUzhODbnH{Fbn&M5HA6Dx3>@yS1f3)fL"
    b"6J$isK46mzn+fp&-Cp6~)Wlb)bHbOP-mrfv2F!bf3B`(1`5R|7HZuDo4y=;S29;?C72>4k@diLppNoiO-2NVbcmv3^BsAmf+aG_S"
    b"%iggI$IKKHJkHSRt2<2ak0wOk3+GX9-BLM~L?o5-kTL9!bbeIiKG!ZbP4Ykc?6c$09b1@sPGr;}w(m9P;Xv7tkpMGtJluv;F?!)S"
    b"sKPkm$H>EiANG2tq)XU~`})3QJxgoSO^H9+mL_4+DxD1}-A=`NkAkE4o@B_TG%rv#U(QaXQ;zXUGeW*^z{V_Na_uA@05}x@QqEhs"
    b"0*7i0%`{({k2U9MJfD-))cM7vleEF27ZhFZE&bogpZa$>q8IM?9BXeWhU6bZ$qJMHkpLW6P4rmwVr!28_zRhtNu*qg;Y=Y*SF83|"
    b"uhsVQ-9@Fxtn`aLJUcl*?jgGfwa^i@T7@q=Z{EBSA$<X=a4AL?TXzXNXU4>a5?*>gEQ5HZucj3FIVEP~e;+RSQUlX}Nb3{y!;PYk"
    b"|GvPau0R2nAeLf}TKnyGMgjTvaIVe`X_sTRm?bzvAG379HU->3Hf>AKWqp451+1Do`(SxfA7h#Y3xmi+?t@ekn#P|L7L631!Mv1F"
    b"7C^Neny^_Ugo0Hf;vv?6&XwhS9tC#>Cz75h`7A>!h29jpiJDTte39T09ze5nj2O8iYmaHci6;jWlO?3FWG~_Ot^X)fyH_l~dQ;88"
    b"6a2{Z@2vBLmeFdiobIMly%0@{wfS=d0F}>vlMVvb(zcieH#5NMaLLIjmG`kYo+%YPAUWF;St5m;ojD*9(3_qF#ybA)bD$8N<fK$`"
    b"-STshs{6isdSRKHL(@FTSzf&()6NPxGGAJmhPan=GEq|JO*9=@+R2U-2S5zH<xIDsV`H=24U>^dS1RiA=`}g5({i$l17Mhk7aNFJ"
    b"?!8Om1MJz@U)_W3VWw{a@pQ$iVpkBKO1AVQDOL&yjezwss~fegxtFhb+<@LEB-(H$`TqzV(2R+5zD9U1yVL3Njsr?)$nmL*V(!RK"
    b"M4N;jK<6-XVH}G%ASNOe>4;WIpBZYe_n*{KsnaGOji_g0-y9^gz)*~Jo>TVD(h3b&iku0;nefoLgmcAY$+`LXuUelDq;AgWh)GQU"
    b"j<Qe6foU^E*YCh+CNDaH6Po00<V4{_5jJ15by%IcHOXnWK(@?zhY3C-pOSO}M&F4;GzO;9V>Nx`lVFJHgE1=7*!qY5;V1MYyZN|9"
    b"<fv~b+c2gIiSB|~fDSwsoj+qhk~N%_a!0ec_QziUb7ow<@bV>xU0a1(>(FaGiltr0{_Z$Nj%yOfKn|b?J{q}PbBHA=jOpt*z#ubK"
    b"jC$qX0|k?>MRbx5Yw9WdL?^MVqLFflAQ{^tdrnzmijbIqI0yU>T07d+?_&z`jxFImaNM~n*%t)xABJZ%#1~wqe4XLnW%u$zj2Cm&"
    b"e6=m*1w<4|O2o=_ewk6v;KM6>gkkQSBsp?NH`~aqArc#Kfaq)4rm^})J<@<ADVix2EqhPk98|~4yLnt<;OM4?%1*TIhS>x;*>Php"
    b"2!sVG#=ZXzXBPS#j)U1v$6hWbTYGt$DNRPcP;2SWL>MGA$mAo=OpuMA6&je0wJwZD)MgQ<t@fAU4Z7Lp`qRq$&Fqd6UZ@8;ffkas"
    b"sU9L-1VQzuR_RT<yn3r;r8~}q%wxgHazNS%fvOs%ScA%i?DV|%2?R}dMsnoL)nu?U3LkM#Kl$-2#MDF!e;G;DDelFn$XeO%0~Y~&"
    b"7>u8L(CO5wFm9{Vox3m{Ta9Y13=1<~2C;Sibl$iA2i-PEhji$}fx-<h<Anuhu!RIm1hC?~a){9%e?jXZj3-s0?B8&5;tj9mVZu1}"
    b"oyij+&ACoboD=XkQkpZ9AIFSoD2j@!1(CscYTd_jjo`dleEc^Uw*{r9urKuM2Sx-92QZ|5XET*%ih-ecc_o=~0o_0kENAA2l=)qZ"
    b"$fNH1C2XZ4hS#AnX9iu)>VGL-OnUzm9tM~QWaUwCcpC<BK&*O7AHKBAV~K8ZMq%VGP>}y**DvFkc%wJPC&ef*@~eIFhfG;X>&OU6"
    b"!Q(JiO$jD*&eWhR4yC~RolS`y2uva1R!N%{(E`ly?`+{jDok+d(S+e825t)`u={+gdh0*R;}=?kU%#`p3%ppxsDvVjV$6VFq>t|W"
    b"W1CT*?gb<cB`0A9fu+JaN0ZoHEPyuAs!<R;Oh=Ajfy<PZ955YUSmV&=dp1Fc$pE5zVkj0@@@pj<R|u1s&6hZP74x7euT@3}S(hUw"
    b"%8sSBh)_w4k$ldC9Xk&T2KXD9yTbi!3aGrdPq<mtCQ?B>7lGk`F)g7xC3P2APHkvoyQX$l|4`pYpMXBUo%2IeSd+s_ADVMAXd|_%"
    b"gRuauFRhdAH_n@{o!8%9^oB*c%S28tQDiGT#oRciTkC0X2TYu`XPpFLYQ1Dw*g2dFfcBh`BvoWK33XN#EuIkft0bK{#194jn6?6e"
    b"%VF=**FVTt&6A^ORSk6=<V5$kfB@5AROM%)H6$D3;06fFTHSc>{O~Vg$T&xc&d6G3(CG_tBh#^8;^?nzZqU9iYC!HMXkb`x6L4Vq"
    b"=8?YyArv;wd<iTqwq9>j$ky$|FW2zOjkB8LQnIoYOEI}$`A?t5;^H2X<JNfGmpL46iURU6EAbU=ycaHp-lpqvJ=t3t*FVKD#sj%O"
    b"7_(8?>iwZg{<eK0Pi&#)e<OnJ#>+WHu?6Pv<G-%iGjsO|X9%xPRbL8s4`U{jP2sKpQjEPA0ba~BDMbXJKXugO1T8ll?6EHio8?k4"
    b"_ZvV0$`A@n<uAZZvg(r@$Nhzs{7MsziJXJ0gEl2n8&USV?;dOQ?;h)I8&$J%;2rDD*Y!rj0mO57SLMX?N6KE2lt%D54)U5<6IB@;"
    b"Z$VC4q0$m+pK&d;^U=VH7`;vmOsC)B9=*NnI~V<v-oP0ic8_}nP&3!y%35@Fc^b$hTmw|2hYFdBhgYOiHenatUeg(Qc-$Qh`*>Cg"
    b"_Y=Iz?!WGR!xz}5TZ{o$6Va)%yBsIMf2-Dc6y8Mc9h~(PHX5Zm3`0;+SJ|i>tFF|JnN1~kPZ(73Y$k87edIrkcn2rst%)kcnT7hY"
    b"Y6@RP+8KedErGFskl)qpEHXM3T(^#ng><&9M!uB25waAk3wAcdj?RX-@d;LLdbMKvtfV_d2!&?}qK`Z!$Nqib`S$fo+uBwSIXAL="
    b"Rb&^HxAX-6aByg0yJ2*P=Q8tvoU9iWu8$Qo!418IzliPUCA~=!ctu*@>x%vcj|(`<SM@+xXPFEmg(DYufqa7&j2iI~PjZ3vekGAY"
    b"(KtiJa^DCuNtnzcW)69DK-&Bi#6<dq0_rLP`n&LG4Qcv&(Z<y@4>ftb{)yuBrDbm=&*SA}5<H4{-5b%si7ESAKN6tNL<65)|Fk8Z"
    b"FlcyyS9SxGUA7h<|9yce8zmzl@jJFRp@+g)Nb7tqbDCRuA_D9aCW{V=UeK<<Zt`Zrm@|AM)3JV3)BjUW4>6^x)(?lQ^&G&MJia7n"
    b"Cgp&<5NLZm4*^S&1^e}H|H7QQ67A^3fju;VL&u+a*_#FY6sJhba_fC$|8F9?xKt+@Zfj{A<<TplpQQcG2EeS5CNn6{Uo3=nY31sf"
    b"2@XU~gLxF<y}zalMPeaLOQ7Y_C|F<?0QZhp?AM?Fl`<Q^woI#fjg?5y{7>Y%Qct_K6!#Cay2NPFg7&2trT`ejAV#CKF|3F?k3Rml"
    b"*t#dh^MS<~XJSj<N)zWe4ko-pzzp*o<?O#4GN>{3v}L4y5gGcEZYU?w(r=(xf{Y>qLU@nF3*EyVXo3!nO-|dCU8V6lLve+2=6BG<"
    b"PbIK_2<?;_J9IkIk9ok_dyvg$p6`%<>ZhIRmVztH9i_EnM_4;5>06zyN(|?uoX#c$PuX;+&f?znrY>#W;-LWVlHUJXq%GW@38mQR"
    b"F#qmxcLIAh2YG+<nVZ(g5E{deX5&+N0n{G;{|zl!SuK&0gpFb!5ECiH$;}XitzLyBV7_6jJ&H4t0%Cr4eE=fMPk;~dDEDuW!o_$>"
    b"%I_NyeWcm?#Zq!xo~VeD<ByP4OIV{hI&9*PldtDM*YkzU&;#w$350+vs1mA(D}ZpBu(VaO&%F1&L`^Skdh>2@S6X;yOXXX68<@43"
    b"1?)<D5CyNu9z45dl1g=_0WL6e{_;HZLevw%>hL*8Iuvp0`FRP36zI)tJ_<~lX;pKqb^mDR1I5uIrz5t<<|e1<`w`C4kaI(R<1cil"
    b"OHt6_%K_*I=@k=yUGshQ0r#TgKL+svh-03{(JT){IcrQ|DCxPN2z3+A=^)^4KU)D9V_MLc6daj3@KB{olII8S<3mhW7<j-#ZN+{R"
    b"7)-x_kfaK1?bRMz`#aepGFM;=6J$5{YncKok_F0sMlQhcr73)BtSUk@#V1mpcS9b8mY4&BMQsw??XiQY9FlZ5MS-$ZlW&8?yX7dE"
    b"Jz^!L=BZ-!0S!Df3#8|GX(O1+Sog#8<Ep(n)6Dwbro*{RW#~Q;hfel5iK3+ia*m6`$`xO9=4Ly}iTYMgA|2J6E8wk(@HQQ-4iBYf"
    b"#HeBhD`Ax?=65^oo?r|bQcp;+jc>*E+Nv{18B2PUfAZBX2+^$+kEmKU%olZ?p9-reSH=v`O%15nKD1gQ9flU+wAIRsK4pePU5h%}"
    b"gt@{&TnjOz;f=XLMcLdaLnd14p%U4?l-%AkbdiRPF`pQJVB7Gy#+lsw86Ip={OjNTuiUeXjX`XY01jCwf8pIGH#_2m*_CnlFhf=}"
    b"-4~dv*vA;XfCQMpOX5NHSjSsdE}e6zYa<#OR#KV)NDgn7W2GbRr=dIOslyE#;c~R@D9gw}k4*M}r}Az~bWgRqkEh`s`;#meVTAJZ"
    b"W_{B^T%@mPUJ8BE%EdFaKN%Qz?raIPb?jq!Fgopj#L=YnJO&=fm9-PoAo)lhk?Qi0rY243MTk6s=E!S#3%mi1(Y64u-eOD!Cz1KL"
    b"<yc67>tl|Rdo7IUD7#%T!q2P^oFzs{2f=id|5DL0{-O%0Evj9(^29Pf#5Pwl>XC+4Sn?r^KA=uyQ#*dj9$TF+7bRiKWrrAxT|x)p"
    b"GS}!n36ZqY<~|FZ62wxRJ;5$&MEMr)NP(PJFX&rofvd3S@Q`3FT=ekfz;^6XW=v6%#Wl@QW=8*T8-S>efU^DOe##>N76Lhljy@dd"
    b"lQRn++#t<0QdcDFw-FDUsSY?!qOt&^JK6IUZw`l>r{xp4g~~lx&vmN3B=psfp9#xLq0;;ef#H<sK760C?cQf)_Wb#5@bQ<}cbA|2"
    b"Wc`RmQIGv2Ph6fhSoDxan%^<iIdi8lkptlc`xkMWn()Cb<|so*>mtM5l%$zzC1ZiOVwR*qBPB}ahC2Kwzm7ZcJEJh1icZnFVaFId"
    b"EV0kE%VpuqkQ4y|4}vu?$Q?Mwce3f+&1F0LirulGHQ|HB>V(2c6?Vhu;!;Tmror^E9ekeX&wcp4P2Mnt5XAtmY+fS!x*{LQp(Ib{"
    b"9{gCv(#nbxpIUdaAd+_oEN89pBR#=jTGrr~5oV$PzBhP_NsP77)TGXP-#zXhef(J&!<Y-^lHGqnS2C>(F!12?KpE=-lZyJO{z><+"
    b"V%<k>z|xb<tNex4Jv!7(f!I$wPo<O~IV!^?BbGn@^}CPGt<*`jqOgqrhbdFdxPIvmp7wa;3A!3a*3|}b!F3_L33?kNdj?yZU>A=`"
    b"bk!6}vIaz{;)PO3`cp)(fTp5<G<B~0la&}vmGN?C9^%bO)sn`^WTdW}+C*tn1*1KacS{rsghU?m@yxT4k2X`tpOo<;>-cb**J6}n"
    b">GCHSZ$(h8ml%JkMc(9wFNg1x9#q(Q3BBkz5tg$_2+p*9uGzIe{7gDDG-1j*jUwk%89gVmlT4@&lYt6byR2Q`4@-aPS9^E!McPEv"
    b"jT3H>I>m|VcX#qK+A9vp@Ubg!ODXo5Tcsb}MAe^Twj%>TTEG77pQY>g*pG$(Ld+gM3lUfeRW_^`4Pp{aHwv4ihbvkUDJkU}D#KVL"
    b"W{`1_1c?gqw4=?2lAAfJhTc}aM`I;;`7VqXCs{wgPYQdcFVt@~;^3Pk6^N;H=YEiJ*}{0tvDsEtN7LY7_B~psC?JlTv5C~{BuJH+"
    b"B6I!NRzNM@K{^(f5k84c&@j;c+3+aunl5KziG9TL2$~^_@Zt&H=+eu)hD`d6CdM2!Ww!8V$nDbIJ~9i+wy2_c>=N#wuMHf+D{q?="
    b"hQCH{B{Eaw%38RA?g`;Df&2L17Ct#Rp?@CWdgOaFpG(ZezR68fuH1>AV$3aegUg%eKPpPoCd<Df5a_C|X-2AM=rxB=rQcw7T0G%7"
    b"o%pnkzJ7s(t-@+X%cK`s1B&cK6nACSdf@f+r}TvHz(1|^Rr8FWtb4`f3`6Rm<MG%c;wW4S$iudf`^a9B7PlMu>{~&_Nv8D2Dq=w;"
    b"2UPkQ->$A<XN}{U{Q{&(2As=mY57h6oO&}OL#ULWL>^oDd#)sn-mSZ_RRuSo$L5e%aRSA6od%qB*SX0;W*CF~expcBDg}kmxiLKC"
    b"M`m;V(Ilu^cw`)3LeA{|$bXb}1n}S|l5exS4k{gYUvFfFsGVpON9HB<DJMLP{A>~?Mt*+J0g_|W2D2i)qz@!38l#aNsp6UWT%y$>"
    b"d5UU*jfA~K?v*};&!?mjwUh?<?-Dx1sFdRG6*I{>k_zQ@qE;PadliJmE{Fv|#X*!srP@rymXMrZB{_NwXE|!rT&j_bt}Ch<FHz`^"
    b"!Uya^gyt2cW-W&myL00YF!goo)hjHWhe0J|N0D!xQsIBH<nIW7m#se&kOCw^eJH?hHmn!9@bM!O(6ZZ)1dc*(d`0yS=--$1_H`N7"
    b"1f%4Y;CyX0cWvNVI3S$;UCpv7{;Jto?wb%N^RpdNHjY)zL&Ks6&BmwnAlkGCDYP?nFQgfnEDm1P+do;>kJQ_=gs(?+O5l)TLlO5~"
    b"(41YuAh8_C5J)O+YBv&&B56}uF;q-4$k8omCuiHkOn8(pmr~+|i$#dJU}aTQ6BG(IoCGjsxhCQ1Dfw2^ALZ5OZma;YB1ZH7+uXM;"
    b"w~ZtVzV}yPro#iW1xWx%N|bCm4n<KC+mtAily7Pc0t7)37H=j<S#nQD>{o2W{=qr#`>^lxC+ABxGphg;fC4Xe&(1ocTM|%JsLIUB"
    b"%FN1(bW$o-fef-YA=6RUJ9Ek=r&gIm8*o*C>2fX~CtH=LxE*wnm}M*T$QkIA(JbT+Q9szADPN%2l(VSjzyIg|2~Ms}z!*({3IqQs"
    b"bHIIqL&8Qm{6qOY8jxHba`>UVWZ!JKXW)pdj6GiXhK9vEcM!&;{dbKFlnV`G7E>5(Z4cUzSmte$##lTi)o!hepRM&Ou@$2Fx7FUX"
    b"Z;ws$?z^{UZ(aATw<XVGq$s<JP)g-{=SOicSOJ)2jhjvv$+03iBdVYn6xzZ1?{R4(FvdoR%W&mjs3WlfIekvV<Ce0A%-2t#Xf~x="
    b"{Vv@q5S<V-m{3|KR)z1jF`Z(`JrNWcq_>XjGFoR)SqfJ|*~|=#C2QVn2Y5NdmX%fsY=Bg#+Cse%%SN?H3Cgsm#Uu2&FSa{*oIc|("
    b"n7yyjvJ7;=mFHlL3<%lgZENPvF~rKE^2~9^g4mk`_L&!n7WfE7hz`aPpu*aclEQvfQ-EW`Km!VR$g<$F<HSw7I?F+ZmSc=1vgh{r"
    b"pZ~d-yA-~Ikvso6a-%u~$!kRdTR0&W7>Q}AA6(fjP+F-vYgRiKO5>_qZ=W_W#~?XKCrt!_A(Nu(XG8oy+Gl6OXP<sS^@=Q>EA9P~"
    b"+b~*nut<s5(hn$F5AJjJKB7l^yp9?3)K~;Q!}-9Y1ADK`3xbhakrpM6sVTX|!yayfXDz6`na|4x!=#3b=b1OTS8OHnl~=}?+=|VD"
    b"{10#w?gv+fi}`dEsavp8plbGc_}zaVi!-FRKpSTzS;n$-)fTC5xJolqrQ;sR#+8=`*k<f7H_pur3H5aPm2CP=<~pXfc`43-FTrnb"
    b"uB|$5XyQP=W6xa5q(i$4|3~9oCplOer>o0<rQ73dX{PXj^!VRpr_KOP2wrwf(YbP~&M=+>KyX*dC0{ZJh@gR{=XZ?!i{i>%sdiYv"
    b"D2Oh~IsBI>Xrb=FQE+~O&KUOCLtv|IdyJq~J2TY7fJ5D`n4|2N+#q5?LL^(-I}*oT=5d%l`T)NhoqGIwoE2&1_xpI*J$g1j{g`DE"
    b"$J<z}jOFN@E-_~u>c?~2ai;S=MX?AmMo|J^>4*LdU~ZBbn;GY59#on;48I8{iUkt5jxWzFx{BohN63;Q$J0kQCn`Y9LxOiCCbF`t"
    b"tS9a5INwRoL+_c4Si+ZBGiG<$HL`VOyN}N3xt@%|n2xHDk}66qOhR}2o5&Rdp8P-={_}q?=!m6J|3ItrMoMZpYSt!=gGs`TrO`b}"
    b"NluC`&cs)k8kqa*CY!U(O0v^kJ@BcC<IQ44T!RnC;+3=MEXCIVpzFA=qGK{uBd@$rR<mF@uP}5k;J}f5#M8VJ`=uH)?z}g(u_pGv"
    b"jtQ?4!4g|F624+%C8Y7xeRJRQXCwRBazK|&PCC}`|GnWm{Ho<Uvf@|#1V>k5x<cHfJY|xaqn?xC!XKKYX<7i27S4(N!Y(M#ma_ms"
    b"($9%a#WltkHk*wpA`@L+;rE<)AEL!Rm)1MQsmj1L_3_S+?!v<LNsVd|Br?#V2zW{Bs6*S2Tw9WN<pFT<T^gQj`RGG2_0fJD4Fhj9"
    b"B^z!*wmp#RuZPpcl#)T@D481d98i>QMZLbhlm=jsgK{tk{oMODosM%RhSR0n(<YMD6}EWICwQZ=aVp6VWE<);t#JI*3F;sV9$>60"
    b"CMz=7X`EkGv0Rc^4H^G2JwB6&6Qk$U@HUeVj~4)^H&GG87!u{xFq8jMW7e;fYPVYlC09AEE6xA@AO8#ei8LjhA|}H_2F*4(Dqu%k"
    b"McHRLKAC$Gd;vaJy}oX@J|w1#<Qi<%RdbgQz4_YJz!mx(IzhK!5G<VlYdvYTy5yK7In|S>7^scQb1oHdE^w@u`hNs?uXhxqw0Br2"
    b"K3sg;FCFb2=ojDkJ9P&^Bm?Mb3g*>z;gn|v8g@a#<`tF7PB~qoLhX#UtHTp+)cx)Q-jMwBzoyyQ!L3DLg%b^?5wqWz#cxpNfZspw"
    b"fB?D1LMKxb#mE<AR`cb=f&slz&M51;t_Yiv38Q5_Vr^n<zV!Bf6P~={t|Va61kKfP0Kpt12G8O00?SnaaP>6rXIq2p9xGhRkr^fv"
    b"pNc(ica3b<b%|t#RUC1PVt|J7AG{z*P?+Q;@~_H^K5zt9D`hRS!hFsC;#R-Y=%;a~%^$60!DNrkyNxm_#}<c|zjPz&$IgD(Z1#k|"
    b"kYytoD9JDpqUn=%z53?5g$31DV|qL9odBFPe5|qyD;dD+aioh>y(HF#jVNLqlNvjqWUO;V3BSIH&kvnpa%ePLwKw(CKNS>F)ks|V"
    b"6WLfPXT?a=qvH`&w<<UCa^IrNI2*j{3~o7tuH&&cWmQGgyW8EuaYll#_$)&&9Hf7=KzQhT`d>KFaDGB*2_}?C%1Qhgs9DP~O2jeN"
    b"ITl4KG5{Vk(HsY-Ur@~Gk3{qpxjy|a5E`YH$%@N}O)&s|cxo7yX<B%Phrv_SL={TRhqux~t##5S@rYa*1}C^#H=}GOOdPWL#XjZO"
    b"#9wVHi7XV9^eGF2(yX1XjA>bis_^g%agr;h&muFQfv4@QdmAWq=>sI<l&iuDvrG6yZC2{e8D;KcjaYC<siY+7CdpF>aK=G!ij$<0"
    b"t{a3zkPu(~lnOncf#+f=i*@yRvj0gc_fV|u)&s>-!Z)Y)Bs`)8<QEz+%mn|ZCx6c_t)r@YpQnMF2I9aPdVtLNbAHR}IRjb{!(|j*"
    b"mAo9|(lB?@-LgtffXS2${1cMVbTD86RM3AxS*_W)yrNe{xxEWXj^4AR;)BU5JI^4Q9fFOvhvAl!evXfURo^;lKDEr%(d_b}&Z><j"
    b"tq%(^2BGZX#3?R@mzoYzu2p*K&>fAYf~6XxbTnn`O{VjTVG0Wz_UGJj51Hq4u4D-6JG^As<AO}EFX<6IG1%`V{GG;)^*T5{V%;$0"
    b"PtZQ_7^0j87Rc+<ocg-aXu!mvi>4SwO)(ENs`45nkJFTIn5o>EJ3>Y|<!_4qG~oa8D@PB;F6rgiP_#1h;4W({ZWLq=jnFtB<wzCk"
    b"FQJQi2z>E!HX}W53|RtoV0DD~f+wbgsk@j7^qGrmL`v*@NMzKk1Q|7x1F>sIc_P%%^2O5-hdJ^2DNbY2c2LDK=G-8Jc|HK9v6YMU"
    b"NT&1oat5a=1C<DqL5$22ka(#KP=!(cE-H|?_tG#Nq&8J7zg)1f0#K-YDohyR96~Ud`|dH1tEf^3fGp2bhZ#-!9)lHD>2nsr@}ihP"
    b"0Zu^%-38jPsU|h^K*Agsai~b(HFWKMoP^ebtMo5{R*({SdvIOQ5|k~W#umN`Xsm?*GjGDEk7Y;7C7AWPO?P_?bha8O$MLw=Rf}%Y"
    b"9Dx7%lzvB8wcAfGmd!Y}%J^bptL(c^7+&DV>0-DTqsyE6%2tLTlU4p21hE@I5c^+W<6p1#?boR`W~_~gZPfV4JF=l!x6hvQ*Vk9A"
    b"*ucZZV&)(3@7q{q=)s-uPub|KS&A>wa)KO9Is70A&$p6Dd?7sFNQCDzh<02DU3*xNv=SwR5&;*h={xs;Dwgw6ieh+FlNDwT!ba-e"
    b"-u|k*VLwPX-MNi?9AuZ9c2lt(94tXHZMwLRL|#f}xd{6)DsuZQ#SLGZC>WqWUUYFSu6i5`^nDp%XB_zq-s<dhA+o)!Hm;P*`qhnq"
    b"&$u(%IB-G>#}Yiyu)b2%a~xbzzl2};#jz2a1Hb2+ySPx-8qEgms56q(H0C#_bfS&p9^1nAxcge_6FBB+{j7S^>{_+f)mh_Q0R9{I"
    b"nJy*ST`Tui8j)L00<dB|M%0`z;B6LjfS$!Js6grY{SS>oj8g)@OiX^$Q?Czxn-ol4G0oy{6SGwMO(a0xg@h&AMfjV%56CX?=ofhO"
    b"OCi}mH8E!40EG7WG)M#r`{zXx4K8=#?GwCJuCFiIfW75lK)@0}5<m8k4UC-SC`Fv|Skk=sJ{cP>2!1*B6$zC3ldd1?x_(q(zk~c|"
    b"7=^qj;PJYr+~AxuQ=kpXmd1={m#x!!(`sEcKQfsNyFcBUj6zLu`_jdV4T9WojI&hy@$|uE2U~3MNw|1GXZQ99H17L97cLwunAv(Y"
    b"D2&ZO5!ex#-G_?pkb#buhfUb_QlNnjC{*^me&3x0a1j=tgbP~yM1b@tr5OR_BxZ{srjDi&(rR-^nm`F!QPWfGI|>8cf_I;RK%tNc"
    b"5dfRsk@)4vI*DQ}O4)sP6p8dVSB=Z-X8jUx^G;O(G8BGKLv!#cxCf`pg)#(YM5-Ky_KpH@;dcZ$O)ys%eAYsg+xKoP3M3Hm77re|"
    b"v>>wXN7Ekcci^EQ3oahSG+^RUy8sL$GX(u<ZqJ|b(0#_7Hp$NkQ;AYFu)?{(%VWr^h|%HE;|OO(#F?Q@=lz^o6;<hY8zX3QlGUc*"
    b"Anr?4>l;qe-pFM<oP}q(8GVY-$DlqGTIVx~jiLed6vl;cw_}qhTd$t5jnPY9@27iH4!Urv`AVh4dxkHFe&K~KY+5wdQBbn%_FrV{"
    b"z}4xr(R$L;BNz#W$3JB~CH#PY{V(yOE$AQ+589>iX1EH1F4{d{VeQuCE~bzTXHK%Pgkn<kgx5cC7=vU0ud&^hL<Nk%K}PUo+r6IS"
    b"^!r(@`ao9tlaW3Ydh7}cKYd%c1B}p6hS~3D<CT3C(TDWZ?lu+r)Glr#g;E${OB805Z|;1W@kwUntyIheaAPnDz>KFhr*>7#f?W!{"
    b"%vaQ!B^a$7tf^%hdLOBj%;8T3AX&*qiHBp{%p~kHW4wZEMj*x;Au9^YE#`sYCvRx8#zUM%vrCA3Y-S3Er;_Q?2O3{Y(essoC;(;z"
    b"sT2@B)3I=wm}g@i(lQl2A8kjihF+v&>#2}Fk;P>d!(~M>GSC_SGBS1gI4q^NWX2&75ERnchVZa@S_2)(o9)TWNWDE=4|9H?G~GO#"
    b"X~ulZG~cqGwH~(n`Ue^BOKiPj5^>3Tu~q(W_!(R$K;D~RfyAq7?Tx5%gWge_Vhl>dtSKQz0$70BGy+`;!>gZt>Kov86#~;+1|<l}"
    b"JF=KE{(darpn20!o(dYWaLllG3V#{eldc_<UMigv{6o(@6{5vr?h?EUzz(lo0sHw!uJG#BVg4V0+e0mPP<r*s)ZwAQA4*bf<2z~t"
    b"9gPw;G7FJ!fU{w3HYX`d_QHFCq)_>or|tNN+mYs<J}w**D+~EZfUHzRNjlv=9z)Kw(F1lYI*DtqNH^rtB`aTqtdTds;|G*Zv@e0;"
    b"%)~3aQ;}nE1&XP(W`aA4NHzi_7c_d%*Iz2l_sUZ-8_k9U&Db%H#PGEY;Xxad4^`xC^?x7UofWZnKTaH|8L@LA$65J5&`<%ZvD!7z"
    b"<xlIK+u(C|c{ynyDt+{oW_*7zpN@&kBXy)HBS5?;YlB{U5C7S&Z!NsBH@TMx+gJ70dA((ITit5YI&F13IO#&UNQ4}F*=$_Z>8*KC"
    b"Opaod4hu!)RnVbY?^qX|k5@J8;uAc@x20s4($QY&DBk5=)CC>i#4Qu(@#r4M)`F9Kf~hF`)L2(8zNuPz$*H}97frxCss3h6dj;lM"
    b"k>+p{71&LQG_C65_)!B;m_W32E1^PL*3%~nZ<IxLTKHb7$%+Ii+{80}WgM4aG=68cs(FxM1ITzV;DXLzkkw<2B9WfQK@p}w+R<yt"
    b"zDqSfItZF8Ynr1+BZ#6YlU&*<;dN1zvzX@J^CqZ8A~!|>cy537;r)d8H0CY{_Mb>ha!TW3nB2_yLj<)Z-=Lhb<Uz+2up@;hj!=RD"
    b"HfDV*FuV?B2@Gct1g&Y48U3tuL54(*iGeP|>8OuorAcH2xf!!5gMc+<iZ&Cmxb|E~iJ6;DQzG<dIA@BmU4xvM3L@>d#qLTd6E`yj"
    b"anEZr`8-GhsT`x}fE;6lo}y(r$)g&_6TbZaN9sJVY%739`m|w^LS4px(GY`sZ87)m@7;MupvdokXsHkf{te!d$&G`1pz0CH@krKY"
    b">?w#h_^|v#n<7o2KTe>{c-4pRf#|;;mLiWoCn{$#**-=U1Qe?TsuT?Yt9<m_udyu<(zZbQ^nzU@godtvFX_X1Rmn7Z;XjZZDl(%S"
    b"bj*Y<n%<xvH^M<ncC7`E{!)RzlFd=Fuxc08w$*N3-Udd}U&_bPuRG<tzf{=mO<815)u5sz3+^pHmC+y<SrPllsoUo#9aWRTUNp;("
    b"fXp$|rG?tn$ev*a0Bg2Lx_<nuw19Rz^wh%ggLs=}dlO#~dMRyY8QlG#Tz9Qzt9q&gWeqi9oUcRA8Itval3dSOhJmp?!%YWE$Cxj)"
    b"m{Sw?$#s?sG=T+Uksp0@{`4y35ro;u#<b~j+-t!0-Gky@@1PhYDs!*qi*eI<*7fS!r+vq1d}~||Z{FBfr#1U+_wwna-~3db^*ayk"
    b"@%_!i)vsqCI`1#4{=@r&%fnXj{Jb&UdHZXzI{Dc6SnG@q&QHvf#%bZPQ|nCXr`->Qhr*z6`1tX0XYlF9?w9v#rDFH(m)f}cZD%+h"
    b");~^%{ljY0|2Q;jC)KX*oEL^C<M#6X`F(TX)See#4xUQq-eggGG~Yc>&u8Va-CZ1=HJ3*p-k1j;^_$_Bsr%J@H`qVxx0}_ox8<Au"
    b"{nb}<y#L<ymy1K)yw}gC#`*N<Y<hL_<*M{}G%Qaqs@LAxb@TIb@bO~j;_K3B8uM|vczrs$n4Vu;6dzl)&mS&^JKme&W!Ze&I&2>9"
    b"x4q)mg7@~ObbYy;xS#qD2Zye6b3g8ue)SGo^V&(#e!Q8SPTo(AcYfnxaQWHzW?Vg;H?JmF4_}=9(WlE{f3`e*GW0^Hd+i)F4R=xe"
    b"b@+7i{-W?@=UcJYK6=~xHf}v$myARG{e5{{K)M_juTI97gW8UB`S5X2u)Who^ZD|_$Ljv$+v`t8Z+O%l6h0dz^L@eZ6pf=dy)V`N"
    b"#Z$|vU0i-Fwaz~*y56w<(5o5VMg8oc{Mq}}?UhXZxqjMe)x3j-{jPoCJBQWJJKe`&!~0r4J3SlBc77cc?v3`R#oKTG&X=xn(SA2-"
    b"eptMl=+{Q~YUYd!{SW<{-j}{RnokCwPpftJ%jwy>^4AmN;M1q0i%%aX=6>~E-`>9&ENAY+`M1;M`RwuPZNF$<_Ivw_!G34o>Ga?B"
    b"d;Mnlq|kjg>V1XNM`ThPvOo0qsyJeH+Vp(@^9h?j7EG7+^<ZS*bC)sp%I<mekez{WR!4^)yZEaxb>5U5PsvNfgub=%;!r&0=#1mm"
    b"K*P|@B3VCUdPWU76EAMT>xl+zg)<#m)8$Qbzte5C>#DYjm*qo_$5JTc(Q466J*vSj@aXOAy1K5To%E2dm#*vWM(ebh(T?n;Lc5EM"
    b"c6eP?q;{QdwcXW#hr7G}aJooBFS4WR!KIQZjOifo*^!kyTw#P=+j*76I_zv@tR`_;n>~Pt^Xdph3p=;~p|sXKcjmsr(FDKQ4*Eil"
    b"-2T0*YFX$MYZ*`zJhHsWa=L_u6MKe$%|`i439bvNr%rs0X>=YCI%}<~uCl|hngQwq38ZM+xDzLol!tB;*|Pu?;xiuM5XYu4A7ed2"
    b"j3hb8+7z>p#;_GZS)m!R*Z~gj09z7Nh;DPH0~!>72D-8f_^q#8!Yd2}KVBV>0HoBqZGNHF&*&K5ZLnJj5G`P73wQLaR8Kl}K%?F7"
    b"qm-fOPX|5u7}5O)-^x4h+hI$_H!G=|kR-@iJ9a-3WxHb!&AgT<0vF;*e$Rvc3zbSv#S0Sa=8710vwmuIn$>r}HgPE#WE`%hXyj=z"
    b"t?Qjea781fkl<#=h|@^?B8OEb3So)!(v%50izx$i%%F>$G#Lmq@_Aw3TT9&T%tW;<^EPo=Bxhe__#B9BJT-kE(%bWw<FP$|&Vf!D"
    b"O=s~$hvJ2oGW>|Uh|W9Z^=rjApj(lYxj5EX!Y3Jn{Iy#>S8jl-DBTZ4CN9>0QQ99=EeRk2c4+z?%&A<2phxjkhTC5mn;|1ddS_UK"
    b"M$0h@_|5}rB0Sbc0P~u%9{eM@)K_3f91aG^q*lQ!YHUbvu!VL-){a645EWEaH)o>X8T{Lq*xr*)SCtqg_})F}NR&lCE%t=cQ@Cub"
    b"x+D1W2Mq?Zd)t~XMwavJj9klhoF%fM>=ErgfN+BDv+RzOi14b_wKANP#M^>!Hp*Gu0)ExK>97m7*&O7k3C6Oi+6tl(NNYL4XiO?q"
    b"1k&GZG_nS^2dfz2CHw}&#oWH4O;~1fgkcI7Zz;Dga)6KA-zhF4nnmOVznKsG&BT40kykF`Mc2(H@uL)RvYT}Q^<S{u(7;OsV30c)"
    b"4l;Mgq%k8zb{Rz26;i9KyuGP58)pr`k+u?qVrl^7kG{KD&aB>Y1^;`Qbu<cO%;IDcV{`7D>uLNq4Yv)Co;{YaOn!dmc>7ncjQl?^"
    b"+a51&2tv4=)k=K^f?1_b%J?kVAUzFTaNt;+&Ni4}ysVdOBBdZ<!HmT@A|u&)YV@|pCPl`jj5+ad9+Z>cG*^EU*CI-}L;tW)Dn!l>"
    b"L!d5y2s9igjwIp8=sK660QjE6yfvccG4LDtm$APAU}a6}AN_s9Z#Nceofwe!5l}<^Hb%-^43hcKoB6kD_o9OkRqyr!zpd0|nari7"
    b"sN-44q$LH|w>|fjlbg;*fhq8jNf;vGhjL%I^L_fzK8~qTe~_3n(JG3}i-QBBU;(%8Pv=(8o-pNG>a>}Of2x$=-fN8iQ5v-zdeAv`"
    b"Udx$?(n2zIXbSd4CqW1}U>tWD{UoiV7-O^hY4aKAPx>J7C`nG6404branqEOWk^7cE}{kK2Qea2&v(sQ-|lPrmdjfYlSB(TtVQIk"
    b"IikfFwRXKz?<zM}Z?0PJueJ|VYfK*Ld{o$)F<J1#F8W;tqGs$ek2mU1o#mK!J5~0nlj8YP=E4sTmJ^Dx494(<_?*=nOxTGtXKa)Y"
    b"Ov~$&-qQDJmpyN|1=B#c({xc<iz!=9DM{8>KG^2NTkoOd2+0lf9V2}2%5&n<$yY-!#aywId+EA%iD*o0T}Dp)ozkCssOu0d%_wI@"
    b"kg*;foOZ4ie>zx@zkkTGRV{-)#B=;{2HJ-iF?{IRpMK4jq`&V#FReat^`}BVO?rpx5Ku~UmO_7hr%mYfaGS4g{mFkLGwZ&)MucO%"
    b"G!LV~k)k}#;9`6%XvnpH6dodZLD?Y(;N5T(79Y-s(Ketefd;W&fIssro<rC|iP-}1#T~*{kRA?#_m(-z=$gz@o07;`tL#QxL^d3<"
    b"sl9KL$w=v3H?XP@Wr>^)2A<>DBYeooAVb7=nIRONK5M5|tz%s&qv=;oX?O5v)aRKx=w$dJDQ?wpD66Btc1Ia{_d^YbR)X}n@gYN_"
    b")63{jFT(~UP8Npd*ho&%q4%e!SdG)iqMI1xGm!?xh|`r!s}-Nt8>!h#s8)2V--*$VX!Tmt!H9QgN%U&gA)q`mA_tBhy=0Z8N~O4R"
    b"nZ*FlSSmOh9e>GOsN`Ebo~nDO7tGy}_drRC$cw7h*#|7`5M44qA%>L2*D3dj%idSQ=3`fPV!|hjjv9-r0`Y74s&em6mgt(n9P_3#"
    b"3VeXhu00OCrx(Ndba_7vILGd5B{awiL(v7r{`>YmX)e$xP*Xyu55_c<++?a;KQD&U$*%A9G21tfhR^TCH~?^5FE{UNb6@kuV|m$u"
    b"Tn=6_3tXN%OwWDp4L$FNF4M7b{jWKH?r3<&uffI#29z~+j=g^Uy2MO}_z4^ty7Q0WAPMJd-sx`zBhSBYM&B3lQn|%oOdaU0cc{@~"
    b"4T?Devb#foJ{d{{*|e_k7>}5)wRoCq&YbC4coJ*nJo=57${Nf9e>>7O;~+cl9)659G+4tNY2Ex;iJm2E00@)EJOQ^fY0&L7m`q+n"
    b"z?!fEXPy__&VR%?$C^LJoz7qM8|n*mj}fPm*M5opDVjYnTUqD?oa!jKppIwDOI=XMs?6hwSqWUOl3IUqXo{~1W&Yb7062fgObA;1"
    b"owR4B4IwObz4G#=T|c+pw;Nr$urVF7u*Cf0h28Jt=H+{xEV=L}N(<4J21u;oGBK+z%RPh3;Az7wkS?sy;JJZi*B8y?G6~g>8Bn9#"
    b"&bR8YKlUtljG@-aSKef{Tv%xQj@~B+$7ZIZ-rcG+|9C8rkIw_eS&Z?Gg6GMMUcIU|Tjy4*ZCzh{OrKfs4Pfo;8}=M92jeq*t9Md0"
    b"Bf@nb<Tc0jZ&4<_+rwlGK(buYliVT6I+{X9j$VN<YOrb+Fy$-u+)XlbUn2{&q3bVpLj;7O%4m;XgZy~XH@wv$?KwB#d2~0<#FZ&%"
    b"%Zx%evM6b588UbLSdhx!^}yawUMqOlK48)0ESs>HfCP?i3M1)HT?Pdv9{}z*l#AEOVkyy>1e6ak0nvri!>#0El9iT{S2Qf7mdm;m"
    b"j^#BIur{*Cy}o@clfF%WvWl|J+;v<`0f?KBN8+Wo#E(v|Qeo>9WiI%3`$H<M9*A<}D%}rlCUv7g;tmF|Bvo61umoCt(8uXk+VXrW"
    b"AcSrG4$SoB%39zSLe+)=mqj$L1Z@=4>G$_=^5h{J^2P8~D%O*M@n#Z)l6Fo>R;Af6u==n^;OGY7WN1&wpLFD+S1|*n6i5lrjlMVM"
    b"6&<0CI{_3r8yhTS*8<;t->}VKlD(C>1K=ilP4bEY(N^PJG%aXq2&6FWlyn1aKZn?^$$&xvPJGFI&soSmDHu7|t}ns{2=kk*a@7}8"
    b"i&=ez!;QUWjRFJNRf-bLfv1S#>kT4@BW~d{mlG-dCTM)_&Ri5WxX0Pd88g{w{sU%SIcc(#7ocvTN_HGsIRY~xt`y(}djFTDJ8@E="
    b"lHX7Lsixx?Q(E~oi4eo`chJbOv`=wMYq;!-D&C_r;4^hq*;fYSmCh_esJI5OVED|$RRX6$7B{Y%`xYfslpX}xr#st9t53GA&)tF!"
    b"d&&1ez+KoA7d`8c#@nZ$sjJ(MX5(mq=hYlQ<)K#=b5oO~rdqia$r*h!@s~47(%YwLa&Y2L3>jpaCxMlrXC>Ih5E9QPzdeHeWNP8Y"
    b"wb;hp+B=Xr`Sr@%1Mdid7iAJdk_{#%V{IuqXEJ*#!P%y{8W@OA`4>5S!^t@I1V_MqFr9Pjqhd2gr)nzzDB7OLp9ljsF=w4mcNFA<"
    b"6c1JV-bnP6IiP{sEc3OB=d<EI=#n&6w<<;E1#?6N>!ej}pIX=L)>)%jXIajLtf)f6v-d$O$*>qC4nQKC0dqUAsli|_Vgz`KMWs2{"
    b"#dtyo60s;LHmQI{Fi@aaaj1eiyMh?zu{7;QB29bHf@-bK+&LVwEUBz$6<~S6aPkY()?n`;@b<&3!Ys8nR(mBoA<mZt(uc{a_(ZjA"
    b"(h%rp=ssBk?+Gim#<CT<<LUgFM>3Isyt9TB!mgx1RBj`+o+=4og2*UHPuI{e#6FUTV<)clVPb;{_1NE!*E@rg9^bKP<%$}%eEqsi"
    b"KmTTyN}8U}@33KSX@Fz;|4#Al_V_qiu7f5TBz{(p)g3na9)Kj5-^r;jbn{7lk=yl`;~aaH$8U%}QB=Aqr~WqK`5IUp-3~lB);VO("
    b"&M+I`9%b=%b1GFd5LgfJP;Y?6$w-_F3P4e$+4~mkk;X;+L%~!vPU{h&(-XVrRa9>@E0}I(B6Ql({QRi2-&yVIrFBy6)HTY{XgvZy"
    b"na=42-ilf8>a}jGoi*6p9$Q!|J{YLe_*B;-w?nquDr)EBRrjLaZDi+p?=8I%J4Cz%4%TViv}<*%*1EiGbhX8FI&y}#H>v!ta_R&G"
    b"1v$mlKe9$;b*+4=Ls|*jD_0<7*g`rtR(?5a5Jo>1%i>%CvLC{J#h5krBp_R)lfHLPInGmVU*z2u;8tTjgcv?R9d0~^0o<1n2*q6}"
    b"8>JH4v4WKy>8r0%z)_Hn7r%pB13#9F4VL24ynm&_zLH2-Z3p3t-r^Z3W-fY7;=e7=mo4Vy?9Cif8FalYCSqe&=FH5A%%;qO5%CBW"
    b"tfmon7spOHCo}KfROt;VPY;@{V(b+6iHlZXM=QW`JbSVqh;;=0AZR2`rV87jY`<p_4QJ@cX&>BYb~}sQ_BIzDk{WT225^qN#-0N6"
    b"fTzSg)XYnZoGS7UECdX_Mb3eT06J~!D~1TTM%b1{5m^9Cgxf7wO(n@_pjZ7vw_UBFvosDF+q&>pSARJu=7lmfbj=Ox3Fr+=^j1QU"
    b"Rb-dn@l9xD>_7Y$G`fWW@7P$e_nYn#{5J*AfUZ)Zz`NKRndrNIUul@OE>Sx|jO|0IhJRDo8^UqHpHg)j(Lx^O#6!9czQ;YWd_~<s"
    b"=!ziEr}<!%tUR0hWdR;(zGqX77g{oCw6hV0AobK^y{KyVqois^p1g=L6M6AYPGR_d2b+s0x0W6g-?4G=*CLLcAQ=gYaE=xD?^w#4"
    b";Y9*f2+f!;NdVyhu&i#ya*PEgfZG7?sJG5E%vJ4;@GnYnNO$m<m5}dWG7P4no-A$g*>hw<Arpcyhn4}$?_$wG5YEqmLN4p=-*lC{"
    b"PJ3$ox>&0lCH9~I5BN~@APsrE1np6`TE{q8(a6zA?%P9Y7lEeg>3;@h+Ew#_#^0U>1N9dkw<u*!IHs!w!TRhr*5-c~;K5yt5-UCR"
    b"*G3Jdx5HW#<q~l@PMHh)UJHs8P@Z0b;4zU}CDs1|2EZO-F^>FBPy!=Hr}EBa&6J8F>8W0*8e-X*JH`R+oBZEdP>mR~<)OOI3uDlU"
    b"LnmBvk5<w&6TtvG#Dx-y_J`KFxK}@CM$`e*IK}aoY{tYArk#^=$B9m?*};zESR16Ul=4S>LF|I+lEqvK)Vt%%H#_1RI^OQ!EA*#)"
    b"x<Zi=m`zk-B$Bh}uqGLna{M~d`_Z*xS+d&5DzOA;TIn|5VF?LM;XvGHfKs^T$O6@#U^Wapia$b#Y8m8_ARwSHUI~TC3zCFw5h3<e"
    b"!z>g_2Z!Y&H6Tco(2n#2H!*3L@UC&N-#EG4?VL7i%52#ic|NArB+eL$O|m&8rpO9mxXimJMcs*lATc`6za-*8nda{Af}?=!j84%%"
    b"<0G^S&`8DkdD8SAtvKK#5#J7P)_TuWvVaweNi8X{+#W{EF>}BGMcMgQ8#-~^QfUv3ADzG*`6+9dcM_fh9Lmsy%0D{{dgbH0?>Ims"
    b"IAX~ngis1%@b!sfv#JSrSq+kQbn`Z)nm*qEdPx6~=eQI^2@rmrPbc^6h8-_8Ep8H>I~#yf5GJCNGB`F(6A!@n5FE@>h$gu>wToE!"
    b"R`f`uqN%~IUq*)E6kxpx-ZTPaG0zJH%mwgMur?}72SY%KNHP;<3E1|RGvF^+IBzj}+=?{4Ic8i&>jbbR5)-UwkKG!@W21bhsUvT("
    b"7`XzFXH&moly{=;GVnvAJCZ7N17!eu2+wxR<Gb&Ia=1zq5mNAt-j3ac&9haD1R4WU>}H&*y)bP);CZNs_;DvhOo8Ytx{^azM~uVp"
    b"^O|Dp18m&6JyJ>_9O-%qo|VIAwvw|^k`g@z1)Br^B%i><>j7z44(uQgivZ;kqMM<YO9LB3y>z@+Xo-+XdnNpzjWQx{#;kSn^VWB!"
    b"Gj{S{e7tUTFY28}$3o|zS_^}0yLGF5awdA-bZGJln>?QgXw(#A5`qC(2L-M;wvSfUY=~!~W#oazE8;^&IGeze5~OK5s18robh(%<"
    b"7Zr3XRN3zeeJ8F&1pULs@e5NlGXu+WDft!jO|FZEiWP^zYA$rJ-cP42G-AA5q|!nDtekmIE~fY%z;OhMJ3p6M$sn}6g8VXiMweL1"
    b"+W<$Ix7h7H@4}CW&?xa2xB4;zvRNvCWSk_bLdj4?`S%{nL{jHp%#;X;a}TNz@#U}{IranKiWX&4&sQq!Npw49_XV+lz0ALar?=2!"
    b"$Jjs^$o@E6C7o&E1T?CPCKU{7ye>KmiK4YqIWW2=0CjKVA}EyrH=zBkz?>Yxcw2>ed3;!}6O;bG4=+){#2Ju<_w*NaC%_SK*ahgX"
    b"Y66F7VV({u18)*Sizc=V)g*$Hkxt4&9Z^vrW)X_+mC7N{hexkjVmb11q9lbWTH&OWrX?9}Wz!6|D{fdmS53W|D*lqL%GoX$!3h~J"
    b"N5w$Tu@PVy@yn2*5J9*;_nJ_+4ls|QIgUTk`)}raVVRbJDa3be8<Tc34^`$EA1`N&%7v{Ar~YCW*vCC>@F2~gj~Nv(Y%kisf38Pz"
    b"SZhc(^~1uUM#0|YL-VklF0d0iB4<|`$}|$2LaiaA#2klHIiFYO*GlJ!Sb6s+z`OaLXUh&<DIT#X8mMTsx2DoQZJerF41Y<y;xlVx"
    b"PnfU9_v8uD4a}mHm#;g~%-E#a5o@-xjjfsTHbUM8Tpzmb26-P6I{sUUj-Sf?5R5S!KKmd@jrbVJ%MI?<;!P$%;}Ps5!x}=^4?P=$"
    b"(fIxC;u+I5dSi~NI7*TT6XfmCTW=#zZB)t7zDGJ4gQBjnpGE%DVLuK2+;BF~w{XY`{_mJ02!989&{VmvqueEfqqeN`^kG5or4THa"
    b"-8)L|L$rvu4=RpGRa`di9eg~q`#K^CrYq6}5<?h(T<f$WJM4$XwMGQOV|nb+S4_o>fqM!I+~f2h$9R%1P~0b%*bVdjtW%Q$&xlHI"
    b"569o5#f5aAZJ7)D$(R`49#9&O6`hhbZ!`O(i3WK~U^K{VeS~kFtk$b3B<Pz-A>8I7NPTe_@%PLU6t59GMfY4es$`R*=9!pbas>a{"
    b"Dzj07tc6kguJ6pfo{I!7BW$MMbF<!V;DiZ8t%QJK2V-Q05{j#)NtV+yw??!1@?znbUnihwRy<UxDE9oGe&4Ik?<xHMn$=@v^QI40"
    b"s@K=nyL!9RXkF!n-h05JESq=Bsk^)A0kBIh0~)W6Sy8dBI;hR_CDsKTx}#Y|1p$E^5*E9d(Uw&(=QCATj!&kX=iTwq!|D$Z4xces"
    b"jPsz-Ic^q}H{J=3yTHSp9s2Z1av2U!l=GX$>M4xpk8Z)-b>?Vc!2YXeLhTq<`E)Li-Xx~6BsMlBP{Tv^1*MHyf8EJFz-IM~DD@kM"
    b"37Rh+?RiB-7p`y;tUi6<t?mZEU|(nQ7?KqYr2N`xT`4(d?vlgP#QjR9&iv{*P~FGf`=z%U8vYRH@!@gMLqO98ScCB8WETN#m?jLe"
    b"c%HeHYkM&i7JAaS!l<KPSNOgtAs9&Vq`b*9CSrurp0Q_A1zZjkrmP@g*j$$6^8_qmMMgedrnAF@11{qYs0E6^7N7Tu=pI(?lH_mR"
    b"7{$w6as-Vh=%ivzm9zKQ4!~zoLP@Jrt2XQLi)Q8^Ar`x|fKTFosbHd9t3y#fTD;1yCPW$KrC~+{9p+|%^QpJnt@g1>cHhKgD5j|M"
    b"4BE=L{^Tu0)qoB1*`H4K`pfYQv|5@uvsO$N6<E3phc=KA`El{oRf5uy9GlWoN!&=x6>cQST)Zs1lo>}T?F|byS+ZCuVGo{LkH(S3"
    b"_jL|wG-t8vD+?{q{&e(+wrFU8ni~5NSHpM$ei26)dP}^qqA<=Ed}!+ra0?Zqh{1A%@^^2EMi8X!T(aS<8nH%;9dmbBtDVnB_Bu5J"
    b"^9l>y5NH7MmIelBy#rvi>(|ZdM~f<~cJkS~<Y%S+<cxqxKEfeEZ0VS1QN$|+7R6u#6NLwT&%U34mh3ruu_4Gljy0Ndab#+W`h+w)"
    b"VeUW`b-5VqmQ|v7SjTaSp@gKGW6RXA*&1?94FX-bB&7Z(DYwmc<f>hVJ~(x&{^7dS?((gtsLD<l;<xP%<O3pR*r4^(W95ba5~T<%"
    b"b5eQHf2kyKUU}iG$_pizSYHytNO9!FqOGK#wYz#%XX%z@=cpB()GIhKcW|>N?v!p0g1&g`0@D1p+bv+OHGXU3VazONtewSlc0y4B"
    b"H%yz+0*tR@w3qF7b(j&F)8AE_jngXPNYyq)d0{=%4T<;%Sgucoy%0Z)+h!iiVK+`@<SKYnDsR?l=J5RN=!a4~Iyg|JWDs#q(X)mh"
    b"kUz*)*PdS+18zf_MgiMGu_?J06iT=xZ3TX~37Z8*Kx>pZ*=4>l)K5li)P@zlPjQM)y?KVNNEY*_fQi|oQSRy1h<q&YV^6{-@@y$l"
    b"*RyJ)sjh>}ro(aw*)uFbe*&z0c+*HoV<eqgAf3h?6X|g-VVdDe91OR|f=tM~jFXA)u%BVVL0Z`54DWd6EG{7Qg682SJv^NPrIK3}"
    b"1IgrNVn~`1*Mz75wE|M|2+mIyWDq~paEf7=LPhyqr3-eDV2)M%i26rnYwH2l1YOjgH&IiqSXCQqHvNjO3R$nCiZ;nM5dg{Sl>&Q6"
    b"=t@liP>Tbkrx40Ru@VdE(N|WC69-#cuq^rIVrl({*VXb0#zfN%MjBX{YDxxDEFiWw25Cn0tqyxL>awtrq_4%wRI`XE$$NW%-!u+&"
    b"js66!eledu3r35u4K^VHjK4&q!Du?2<x;Ewb&$?w>rI{Uf}|(hPm&RS`U&==Wg%y=EGiRkS@_zrRJIM7iQ=dK3s6e~1QY-O00;m8"
    b"03iT5FzN{T1pol_5C8xk0001XVQgt+VRUJ4ZZCE*GBPh?Z*ysFUtxAJE^2dcZtYjwZX-nyec!Jb`FYps`-KN2SOiGGE+P^VLTFTd"
    b"OGb=6W@emdfqmr%_zJ#*KjBL_9VfPv7?PEE013+;dAd(mS5;S?s{ZL&(=19iuC8dzi}#wv>$9_$&C8yqsf!I?3h{!rY4N<mwwq}l"
    b"Gp#BtJH`t0I^}G<RwP|9S_Bpna~R<|Q{arzZsj@;!!*TqLvy@n15MXkC9O0S?IYtds+4WyB4(akE|O%*CJ-mb<xa+B9=o3AVXRB_"
    b"l1Z@}zo0Qy<=Z%{HZ*qAum<8MOkr}GY2HqC#U`&)w?4mKg9+HN11??-&F10_tfjuWHl8nCL-B`gH+6G2tQ)!{Y#jQ$z|yzZdrsYI"
    b"3thV7tu_}hi|yYr(#M3?Z*N{P@WI!-{pyns&l+Lmiwy>zALh7T8vFgHKQ`Jgwg2?T#m&@rx0prTY}@!I_PN?4+3vHSy&AhYPwf<G"
    b"9fviXHRtLnVfTo>Tjw@xOUYxqLt~y>#iSN{(7Z}hdo_%BZh-4)U60C&!$$QSN|#fcyYq_~UhjtyM><w%^SI4>VCv4hnfi9_R@Lzb"
    b"$JA{uH|<5;p&L@WsY{L2S}QM}KLBm}Deo}K)Q?!Qd!WlZlDM(f8ReaG4{--!nmMJUm*#=E>ZqOhWu#TLUl?^?6ae+W0U1{9#k7;j"
    b"?#LRp^JY8Wvr}^Cp`JO3J7^~)Q{Jjm@=jPQtkwL4$U6pe&!w~6n^Qs`+N{M1fhpfn(pY1ag4H*`xBJ7NhV2-0yXugb(*+4_YOb;D"
    b"NEViiF9JVKAy|sRdtWf-bTB+8mqa$nW=)KHO<8Lxm@z7buuqspxq>cpjxz%Bavl(8*ZRmqAmfk{%@q6Z@A}^|dB}<NfY_`tTEjl}"
    b"L%a{>_5hwoibvKQg>z2ld0NKlvKpzRu!W>|!K<iE@o>4O;G8TT<_7R2$W3^ajk1coEt&gBTqZJ3Cw9yVmtD$33kK?k^{xD%q)Wzn"
    b"MnZ^~yooki<w_RBnX<$pCvAieN<mXwTv9QW<YX*TM@Nf$p*&_VLSDnP8U(kyFbn?XI2VpZ#zHqO$rq~~FIkylIsOPQgeuY&99u}f"
    b"7_N#bOequZ>{7jZdYdd2&pK44qheX7<P_XsTndm%WRne+la)F%9d(3Ph0-z0LLdw0ZfWxEv!nRiaWQ`?7poIoY~}x4{NLtc?litn"
    b"A!KU}^!p3s5!(rGgcMIAWTd>iqvvTt2CZ=^PHugQklo{iY>f8e>4XgCkx9A`Bn6$&h(Ylbe3BU@N;-`+*PLW@9#rU~Aa9gIV#-jQ"
    b"B#|E_Wc5!IGLz<A2|1wdQHji3W|ZJynNZL^5>l4D6dn%~3mKlQh};!!$Q5mZ$0CL1_Ax@vnt>iE@l4T}Y=b}|M-VVr9$hj1Ya5ky"
    b"F4t;iC?{S@5h#IH#u(GTijb2LQF?UVnFRNVn<xz{g@WhcY8IIURT~FCMFssGH(W@rWN=zCME+?)UJoy(H|zK`M!p?5Qn)@|y>8CF"
    b"dG&HP@Xs(Z*MHB*>=7=08WR^ng1&3eqOkiAMM8fB(ormk6mT(eI!bA^VL~T?@Ts+vTaz#&P&=#$sE<tL@L13)ZkZ(_MmWh7eGVoj"
    b"LN=sSNLch}s;0S-23=WUA%_@>2#7ck3@&|73tCTTXqYvm5?T}#Z0V%HPlga;LgbLN<P&A*$$Di{l7feTu7xz3MgGK~MT1yb1f5ij"
    b"SS2ILtavJ*?BEKc=q)JCz;lTsx|zYg#S>*^vqHylFKGAoyuP~xW#;wvaLq$tREnz?%j*!i4dC6yxm+!;FU`%*xJ!Q2AlB;L`uE@P"
    b"j_^LP<-P9XA^MBD=^p-dJ;0`0H^XLLHqHAd7X0zcuLt}Ya_t6NKd11oKReO}j60k+HA9=vzx?<F`l~#ne!SBL$S_d(@4xMQdy}Y("
    b"E9(1p$^fQa;a{Q#3UyQ2ZZFo=!Fvo}YN@<;%ILpBUFYPH=-pLJG899pjPvNMKvJfj>$A7d{sd4<0|XQR000O84Ow<wJsdBM#0vlb"
    b"g(3g|9RL6TbY*jNb1!dmb7L_wGB0Lfb97&GWpi_BZ*DGddA%8HZ{xV}yMF~wMFDB!D2}t(y<4mg^?8%sV3Q_@vuS(TfS@Hh)<qHp"
    b"QF7vL@4t73q$KL$+ZF|CAhAWx4Cg(=k>fb$X~A<A6w#KGtL1V*)={23vz(LXsMruj)@2I2B4sg2M95<z)}+{QlJPvsHh>#T-*KGL"
    b"C`vMs7bGZl8JDAVE)tC^L@bHfjPsHPEZFc0`Zp<34V$rI6Gy8G@){m1pu9}8orWr+gjXQI!I}o5L<z=3#++v(4HbhlG~sDkfnLDE"
    b"LZn3wyo^SRi>t+F`sr6PBh$BZGMV7t=<Iq43vVW)#q}4uyf|N+!s9V)d_MgL{d9Hlfu7yWFHaTFXf*muEsLA57a9GN&yKxO$k(+7"
    b"snVD0y&Dnutauu102c*wDP2b~r_}RvE=9cMuIFcfk{0rQ`aq6|qttekav`J)XdcO6OBD$}+dVsqV$O>)PqlV@_)k%Vt}Jp_0eT*A"
    b"iTp&8$|xyghGwJ{cP>I3-V*j01;AUE^Lyv)Z^zRqU7lak%lXIih4Y}`m1`irFEXCGPQG$H!eouFsaiZ%8z3$V-57Axk)B6pGkrSn"
    b"8pKRWa%Mm;LA6n8NTC>%Mrl+~>PjB3$2Cc>IZWBUOrt=+k;d|07Ic2I_(X5cmy5eGK7P8o`b-yBA5PWNCH&BvCsVa>eRFk7=NA{v"
    b"!|C5o7tPbn>HGsc1%s#h+E9T=Wnpok=mX|Qdc7Fch$x4zW2&$EHWa#jPG!Ji4zLYkWuT8=&gt#><>?JwF6I}f#!NN(s+1kHSg??y"
    b"Yaw=!mCl1(aWE#<X|wL}9ujL)&%i(VBOK6`v;_r+AV}c$En?fCBlwz?aRGRL6)A7;M4;llRH+Gto3wXxo``}|$&xJQA?%+)p5lWr"
    b"IgdG$3g|X3J1|KS2?{<QM(JZsr7=Bt?1ruYd(bLp7xU#O`pbN28zg7R5XKE?ZGJffjHzXiJi;%}f9+WtkO1D*iP#Tlx!M(+ysC+L"
    b"KDsPjmFqRn-O51_&Fh)WPk2HTmeCB-O2zuPCe?`;b0iBxNNZB8-HIP?KV`R3;+SA&s2Nfl`!JvLsNgN!4&E?YmV?QI;(Ld-!=3!A"
    b"l?#SQqnn^Glb0#flF67%UVc*F3WQ?X8!IQSRuunw$!i?yPh?q$;E4ozF(Eu<tC&kwZO>Qyg;*|6ROKPth(U?of`5vfES5LEMd=py"
    b"i=3qr5<hr1q$f@`kfc+g3puPQs+v+E%y|t7S+Kkq^t}1?HN84JTb|xpz6VSoutGX$tiiI3f`%WVoY!Fk%!>6|a>$WTzgYUnU4=JB"
    b"B4aYOayovZb;r2(8vC6gazI``U?EvKUtivye0>QgUtcEh_cn0agz#gW6H{&zy$6P$9&~NtjSx>1aNTwV(Z-CF4#!aAAER_;PEf*B"
    b"4+A~}In#Ktl|{!xaefMlrgx`{+p8Pr!5j5*JLJOOz^SR+rQj<?6i~*cRYHnwR+$l@p{{1~-nqTIemj{=od@J3lF&p+8{=L%@iA%^"
    b"z9&<3scRvN!}*5=SzdjdqNxigEND%1(fQpmsW~80lzCt|Q%&(?ttgI~x~{cn$~t&Tgi%r}QKuPdxr7GUr@zX+2MW`(&QZNb`xI?;"
    b"l>)#)+s6#$|5kx0@?FnQL1U9}Lf+3R2Y;`ZUiTf*_G(j#0x&ya5J#yfhU!?KNX=-k;I&xY2X58Ac7g06SX_d6pD=zpeQ^($#~@-Y"
    b"Nk`1@i?XjS<Hxj>7GW^0$-Q+jS7vPjfxiSiE82Az8@4m-GMoo&VF9GgTB{9#-PWdYMV^#Y79z7^&f?Pc^~PcMJK>haCI4T2u~v;f"
    b"ai4C?Y5!Lh)!Ja;mZbrwYv>RvrKsPQ<f}4#<VaU-Ko?VA-j0rli+8qHy%xEV=6M6xtbu;<y`kHdL)|6es3c0=`Vu&<SUBv{@%n1O"
    b"%&ujHdgiv0eVu<yu7WNDGNL+krv7`~Y+@-kk}8z2U+9NU&LYVz=ssI5=?`Z5)M1ASV(38VW65RV8n&vt*<BQJah>yR#Gm(G%o2TZ"
    b">v^wUM)m4nor);Zb@WJ|_^v8dLWbtC-~8uH)hpQh_Iu}A0JlkQHfj#xVjY@Rx9?%f%hAfs9Z56jo1NC0ef!ZoL!_cmI#!h0=r)oi"
    b"iz&oe0kJCKa`o+ZbwXod)1N&Hl0j1j9GkHUe}Phr0iKAh{wg9AAmgkce9QA4IeDXHkaoBCne&XS1l-Fj-BfisD03Vv5D1MlMhj@R"
    b"%UsO^8XAfZyg2AcgYY{3(IbB*(~i8xD6W3;Av9b^#_Hbccw^F82Dfvp9v)<|sQfVN8h;?M7<s@iIm_LFkkcmLzu#iJd9ZoXvSWZn"
    b"Y3tPe{M;*?hsN|uZ8XagFt?`n3N$#by#(`h!<`wq&Cn}+fYt#ASMtyjp$P#O!SJ!7Rz1fFlTXcK-hK>3EOKa~@CGOw8XJ~N&qKit"
    b"8yspsaa(4p&i<htjspt$p8gvt%&$Mzye7BzoSxnTkz_(bk!w^478o#9Cj#vrqD6Xav|`3*I9Xc*A!|Sqm{H=Ggi#Kix5#&6^2($Z"
    b"Ia8OqYO+>kz0O>#rluLv*{7RiGM#E+$IiTNm0=Z(j@B8$Tb{0@%{U}sFEnP@EKGd8lJb{=>ISQZii41<xvG_EA>9{LX~kYub3eD1"
    b"8RwLcx+JENSUftO83#T)*xW#u2MKKEl*Rh+M?D_|Agd~1g;edGJ;=2jsM4~Zi8w~*RrON!sbeJ7E%WF^H4gR~K2AO%4|%Gmc8zkN"
    b"lA=Ha(xcYhdt<lGty6D8tvqfmKSQiG!7GH~%<gR45rCW6FuT3tzOV0Z4(J#9%0a#}-m(wxH0{tawc9gn(k+=PF238Yw>`-yi=4FJ"
    b"Dt6nAo-V*$b<{=I>T>(1*7k)qbE5_a-d-gQ&hA>LqJNK@RBXb{H|@dzpCB)TW=GMh{P(~Je}uY)E^&`H<HwFsaIA*fdux8FMW_N7"
    b"e!1ppOb%;|p8A?#VS%<{L;Ytm>1$HGFLD0^f~`pE)6v2ocEbceE9iKix^(MoQ^g_jirxmXR6zfpbDqLkJnbK4C91ZPu{YP&=va$|"
    b"b@A+ySLb%(slIaJo)+xqneFL=m)1IFx|sk|jJ5R0vd)TePOq(eC};^&!?b}6n1jrr+rJE<^FjBeMDAqA+Mt^3pf~iH!oeN<at&IK"
    b"oGuRLTGEt@KL}YJ{U+#6rjX00)7Mq_^~1PTg4DNe=y}XCIZ!t`P5>>lP~*#Qj%rQc5vO^Tsb8o;nR2Q!4Eyy<sucKyEg%M6EL~?3"
    b"HbK4P4vV_u!%g)AFv={%St~V(1h?AKg8`vp!di%XMv^^r!4PntRlwB|VCD)3=wuv@QeC{Yk2&aQFXbeXuuMbn61)l^6LwDO<q_2v"
    b"s<CyClFmsqK^j%MdWG*xC;tr@9hJ34st5=1;3q7gU&1e6aqEJEJNQ}`FIdqk<_4hCKKFUWMv>|PfvST_wbqqbiJ&uqHAc`k%XYhi"
    b"E+?SLhHB>HyKCrq)PRK+kR)7O@xwC7q^sR;3|(yqm#^8>gF4}SO@}%o<F5K;u0m^GhC&Qng20OnhZe$qi)}J7^tTz7b=P(D+xusq"
    b"9Q)I$qeiWK`V*+kb>?@+^ycF)OEP`)`Y<zluS2z`I!kQ6MOOG`D+s$vbe-ic4Q!ZWjXsBH5|23e4amjync3ue)5cLvu|1Bprv~=0"
    b"pv*9u{noxOR+8s-mQbtc2D*j3e`qKhSaaRi!K|lT%_%sU#DIa@jT1&Pi`mY><XpcCGNe5$0QI8McBckv!!?7rsEFY_YmT9i?t6rr"
    b"7boD~nAe}tj*3s4OW3@hJOGhA%0MeB!%6JJU3HRaZSgp(uT@+4Mx<+b++^ua<Eoc0;#my}@LNB^#c<&6Ww@@2f<C)j5)2pn=Tz2s"
    b"*U!oV+4e^N22e`@0u%!j000080000X0I{Q(J<<RG02~1T022TJ00000000000Du7i0001NX=7z>b7gZcPES-xLq#rhcyv%p0Rj{Q"
    b"6aWAK2mk;8Apm^!cV<^F002vg000*N0000000000004ji0|5X4Y-wX<ZgXXGFHcibLoG*8Of54mba-@7O928D0~7!N00;m803iSa"
    b"s}bdF5dZ*fIsgD300000000000001h0go^M0CZ(@baO9nb8}-cGBPh?Z*6d4a%Ep)Z((v|E^v8JO928D0~7!N00;m803iUZTC}iq"
    b"0ssIk1ONah00000000000001h0XISb0CZ(@baO9nb8}-cGBPh{WNcq`bZKl~Xk=|^FHA{8MNU&iElo*OP)h*<6ay3h000O8001EX"
    b"&;m45B?SNgEE50#D*ylh0000000000fC2DC004Alb98erZ*y~FF)}hQXk=_(b#!TLUua})X)knbWOH9*Xkl({Wo#~Uc2G+J0u%!j"
    b"000080000X06cE}{kQ}G0Co-l03iSX00000000000Du8rN&o<KWpi|MFK=^mV=*!^FKJ?Bcwb^~Z**U9a&KZ~E@N<TP)h*<6ay3h"
    b"000O8001EXtuWe;bpZeX<N^QyAOHXW0000000000fB{uc004Alb98erZ*y~FF)}hQX=H3=Uu0!sb!T5@X=ZOOb9PWm0Rj{Q6aWAK"
    b"2mk;8Apm-5!{ECV004wU000^Q0000000000004ji2vGn4bY*jNb1!dmb7L_wGB0dtc4c2}Wo~sYaCuNm0Rj{Q6aWAK2mk;8Apojn"
    b"(ZcWn003bG000{R0000000000004ji`(*$CbY*jNb1!dmb7L_wGB0m)WM6G%ZEtdUE^~HJO928D0~7!N00;m803iTt7-i#M6aWA!"
    b"OaK5M00000000000001h0VHSu0CZ(@baO9nb8}-cGBPi3b8}-cGBRIdZ*ysFE@N<TP)h*<6ay3h000O8001EX3}k7)AqxNi<Rkz9"
    b"9smFU0000000000fC0dK004Alb98erZ*y~FF)}hQZ*y~FF)}h=V{db5Z7y?mP)h*<6ay3h000O8001EXIyUXCdjbFemj?g<9smFU"
    b"0000000000fB_wd004Alb98erZ*y~FF)}hQZ*y~FF)}h=ZDnn5a(OOjP)h*<6ay3h000O8001EXnIi2U)C&Lr%^v^&9smFU00000"
    b"00000fC1Es004Alb98erZ*y~FF)}hQadlyAX=Zs}V{db5Z7y(mP)h*<6ay3h000O8001EX@6Ng*=NbS2d`$oV8UO$Q0000000000"
    b"fC1!|004Alb98erZ*y~FF)}hQa&>NBV{db5Z7y(mP)h*<6ay3h000O8001EXG6kn7_y+(0Wf1@XBme*a0000000000fB^%t004Al"
    b"b98erZ*y~FF)}hQa&>NBX<}t~Ut(`>bYF0CZ(?OGaCuNm0Rj{Q6aWAK2mk;8ApoRF231xC003?a000{R0000000000004jiJ-Pq@"
    b"bY*jNb1!dmb7L_wGB0yuVRCd|ZE134E^v8JO928D0~7!N00;m803iV8yNxGr1^@t*6#xJu00000000000001h0nEPu0CZ(@baO9n"
    b"b8}-cGBPi8Wpi|2V{dJ6VRB_(VsBw`WG--dP)h*<6ay3h000O8001EXPt6B}n+5;?xDx;XBme*a0000000000fB}5Q004Alb98er"
    b"Z*y~FF)}hQbY*jNUvqSCV{2b#X>x6MVRB_IaCuNm0Rj{Q6aWAK2mk;8Apm6tWH-tL002S`0021v0000000000004jiS<L_dbY*jN"
    b"b1!yjWMyw(X>N37XL4b5Wn^D+bZjqSY;<#ZZewy`ZC`9@Ze?P1W?y1uXkm6~Z*nekc2G+J0u%!j000080000X04ejB{67i+0HhZH"
    b"04e|g00000000000Du8{(f|N-Wpi|MFLr5UWp7_;Zggd5a$$63WM6W0Y%g+kZeMeBZ)0mQGBPf3c~DCM0u%!j000080000X0B2nM"
    b"h}Z!D0Ehzs03iSX00000000000Du7j-2eb|Wpi|MFLr5UWp7_{bZjqdaBW|0b!>EBZEs{{Y%X(lP)h*<6ay3h000O8001EXAk>w3"
    b"0!9G<F8u=l9RL6T0000000000fB_ia004AvZ)|ffZe?$8b8}-~a%pp8c3)y;ZewUJaCvu7O928D0~7!N00;m803iT5FzN{T1pol_"
    b"5C8xk00000000000001h0aYae0Cr()X=Gt^X>V>Xb}=$CFJo_WX>DI&b}=q$b8l`?O928D0~7!N00;mLS$17L950Q;3jhFxA^-p#"
    b"00000000000001h0g5XE0CZ(@baO9nb8}-cGBPh_VRLj}b7gaLX>V>WaCuNm1qJ{B000;O7ywlV004<M0ssI2"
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
    window.title("NeoOSSC · OSSC Classic 1.22-aud")
    window.geometry("1020x680")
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
        panel.fast_preview = fast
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
    parser.add_argument("--board-capture", nargs=2, type=Path, metavar=("EDGES", "MANIFEST"))
    parser.add_argument("--tmds", type=Path)
    parser.add_argument("--tvp", type=Path)
    parser.add_argument("--extract-sources", type=Path, help="Extraire le code et les licences intégrés")
    args = parser.parse_args()
    if not 5 <= args.duree <= 600:
        parser.error("--duree doit être comprise entre 5 et 600 secondes")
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
