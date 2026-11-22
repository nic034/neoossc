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
PAYLOAD_SHA256 = "8e75da3c44f368885e66dd269d4ea24854de3dffdbc11df41799216f22f4db23"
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
    b"cyjW{ht8@$?HUKa0Z>Z=1QY-O00;m803iToL|_*wNdW*F2Lu2e0001VZ*OdKFK%UTZ*y~FUvg=4V|HI+Wo~0=E^v8w+`a2|8cDJ+"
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
    b"psO-o9nZi15zh0=O8NdieE;(eeY2mR;?3q??D}u$Ixzi@MEzgXz1xx_N0KP^-d~YJT2BJqC=`%Dp)Mr2LZeXKSk`R-RFm9dSz02I"
    b"s7f{piOB@&GF-~$yc|2!lccj|(mrWzA0+YoM*qotfj&WgiHMB60cetQw89L#fXoPwn}>(HhhH|V3DG*3FzUsTVH&U1e3p3&15^dn"
    b"n?>Fh69LnP(^-Y}U6#u5$Buw(Ar>9f53OwZ{C=iThI@Ly0vbNX?cumfpmGS1XlIn_e9`Jq$B;(bRI8Lb;}=7k)lZnzRA-$rZZqyu"
    b"v<yqwYB^^@VWx0nVc*Jfehj2f;R6tUB%Rgh&H)O~MXGn+6C-(viu3nm|2FoGj|?Cm(Y>>D?~3M4?!KzCSa|bEsd&RxXl~0~l~36="
    b"ci?h0Tln*!dwEs5h$6RMx8N`=iITXP*T97J9^+1y{fI|NO;pF?SdIIIHMCAt7cTbWJ?#8pZ)Cskbw?Ki?X`dJ+<LY@p9WCuM+M!C"
    b";DB^J^T?o?OK#lD{`oolv6^4omz}|=-#IlCWE3|@9(pTC-FLn2*OwRl^HBnb;G?wmZ8!<;{Uvk*Mlig%8gzSh_u}lVKhlcQ89#U6"
    b"V7F($RLr2X+52`h=yXTeSq5%joxkr5`X~L~v8mN1E=tTDw=(FQ*>5_-o>mBuID8gwwOQ0k5KCht?-2qGK}gq$3HZ?jDiGp0%-Yk-"
    b"+QE})yrgBXAoPh1yI}_B*@KrXL8}UQi5o(j9Bxx03shm8F?o}~Z^oXV5)~w(Rg5Ht**bcu8aLYDR`X999&o^Q3;r?l$A+(wAvb@j"
    b"tcT&Ohv77nF!UZvUd*oBb;}+DqvTDX<_YxO(~A9h1@s<=o%3!w1IlABybvfvgsfGf2v2S3Emz^3H<IAWfhi7F^QG-A+&|kyZoEl}"
    b"3h28#2>n|)xn}kczH9TU#jN_kW1bh7al@IylpBlS5&lJ{MRGnKkTPd}3wsTLMo27IbHyoi2VKFZ_nsCrWMJWp2)!NZ5Am_G0|xU;"
    b"6XbJ&%N=`DY#B@RF1vp+Cf<YZ@>X_9fQSr#39W&sfCo2HL}Ur^AlV^y``iAdK{H3EkuhFPr(XDLIAXz%Fw>hP%LV7^SH@ZATl?f2"
    b"`^|Tw-f$f|h7-%3q|xJP=S?Cba;6^4!OTa3!%eL{EqMcBCpRBcvg63{<t#p~p8yBvSx$j<!#P8QgH^|2Nvr_Y7{nY#2$w{IF9a4{"
    b"oC^$^h%pM%A0H=(x>d$viBZ@S9+Vsi*1FDak{c8PagelE*7f>oj`PiEhJyL*NUX^t2ydPd!z6H11SdKyb{+OWZMwzGd6vR(T1Kky"
    b"lD0|R5O1@0u%57WB0%ybHZ})|#&-eMEuIB5V~!!@Y6D3K4(<G6WK35xeo&Pt?Jia@gIfvYVg!WsZLC-gSMw5ekl#hCdk~_ZlZP=)"
    b"5R$&jtJ6zhCEz4#SiQ5Z?4OxAIH52Ck5Bh&`9i0YFqM8t<d3^_ZF*0hy8>*oQ7#ErE}~A9sIzdj;_yR%N8Bk?hP@II$&}?%FZ4P@"
    b"DZ`0RFDH@cxI#oX3i-vSlXqMwd%C!F?7PXmzlQ#YIJK~}_Mfggrx_Muo0GtMT6pe~gtU@a!D}_UH%7Z{)DQO#NWN6BaqjSqIM14g"
    b"t(KYLni4hAQ^kPS*GbPjwRknx^(fj>6Dc>GrLn0`a$%7OuS8Ewk}6^Ha%<o=mbG#h@Md$h47o|{nQJrV?``7hv0u1VXC=8n2@)de"
    b"z4+YN+1UYMd4d`tt0A~|*qBTI-otl-&fGg6JeywHK{T-^aMqUuL3w1hig@^^)q+$mAlCl)Q$<Sc2*87FUV6~P?nfzCJQ#nZO>Lib"
    b"hF_Oeg_$$<W+giN;!1dqpb7{0Hfr-okk?p1E}6$GJor)N$Ack2W-QlG#cTW*rwFC5N3GSBUkWEAl!GvS#N95@FX(3NX^I~trp7-T"
    b"Q1Hty_wifpsj(l!09KQMgi*Z$=ls1k04It(pnp47t$AR4*~YiVmj?cdWo&A)gl|NP<uAXqM2k`V%P;GD>DKFwxb<i@ldX%!1w{C+"
    b"!BJokptTlY_-O$5HUXTC?Z+UT5KL5N08==f0)yACX%i)8f!|~&0_&+3t-Ka%`VhvM#&o2*zi%ho$ytl9zS_gq<EhW<h*-2ny{x)n"
    b">D_qz@6(NVJ~nh{?ESe!NE${~#Q+)PHqj&A&r1I1tx_?emRZ4SSW8qYf5Dxs#lU|69$;ILKj1-LgZ~wSBOb#IP-i$_>U&hd{@fVC"
    b"yNMG{j6r|c-Fa`EUiDvhj*t7mEchV(fwT-16nOQ>zn$+mlOI+Q(8a0(u!3HNZQkv#YflHT&A<ApZmIV(WFy=3dZ$E%X`<uzOgwVl"
    b"NRj~mCm>~(Q9d`G8pg%&7@6150P(wGJT;BW{)G)|@>H)GkqfeYfZ`1>YA<9PjS4Jd6R8kCO3X|XU)F1r+?RXsvf){iGPZrS$SKjH"
    b"5-yiG25~2+Oua#c94Pd;aq3N%d1abZrbT52{_WjTb-!N2E?TPpG&%dY{M6_o1ko#4MI=xH6-NzfT<$=Xi@X^#9(d!#T46D%qdSln"
    b"QSIi>ZzBV5C=i*jC<t1_KN^G;uZ`gwodt;S3MGIA8Fq117%{@&F>1#$zsaw6C5jn3za)Xb@0^0Lk$m@+@xFiDyD%;X7v0`)n5<_E"
    b"zdMIEFGu~0^I;06f#)JL*d2_F6inml5?&l%d~<G`_0F%7?@oIsBkJedcOzqXn(XJ>H$&qbdh-_kOTp~)hQ|N6cUW!JjCcQ(e0SVC"
    b"yD*MG6fjP{d2?|w67Tqw7e^ajb>Oy+%I$W&MY<Q9SDME%umq*3!mrE8cd>#WepQy<(=w^Xr}`Qpfr4%@tGIW`Vpy@9REPr80Hr{>"
    b"G!0;20Y8w#GXxt5)L=Yw+z-a>?0Io#03SHUvwnP=Wyuiz>VSTDcDZ-utcDqmnR=yBfu6o<Sg)aXWr2{m#X-6PG0O`hr0un875;4y"
    b"ZW88tg7vhT4Yy`^OSk$W(IyafgJF4dyj*-u*Q^ep?E`NPI9sr7*mJJFt*|a0@i^r)gXNuiSwX=opXqWZ@&pGA1q|rgVH#pH1+iWh"
    b"ow)-d;L(a1&)y73Te_wzr{FSYR~yUFK@J@+C7p-BC*B%$Ex`La54aY0-fUug@Sb@#m?bn9!A$aVl9i~}E259Y{=iTCe@i?HGmr4#"
    b"gP;2q9hjg)@Vu5NwO27$3p4SkRWT<(8<P)#ESk~GhBG|%yvfgHaXc6kgWzGQHZ(dHm!E{rqs=7GSCB+att+Z-ecQTu@37+t#N-z?"
    b"2rbdlOd&zTf>T<cJl+u^R)u)g3fN%rb$FPp(b8%hwx|X+j};nvg@OrM*O^wbGsQhUY^_}ceVtMVT7?9|1N@X@G^fL?Q7bc+4^Qpx"
    b"#raA9Z3V^28Jyn;VCvt>i;higE8J0?ujMqBfud;VB8Vy<fTC1FV9z9Xh7^(+uY@EeUh-9Ju{?FfI&fW@Ix@`Hf>Tofq3i7u%U1mA"
    b"W(PV`e$~{Q#ICj5#6c!$w3LgQwZj(5MF0)tBKjpnVH5>`m8~bq?&CEyf^r<o3dpXN|A^dfqfY!UJ=-h)5vGl#hdtw;Gh~}Tp@qye"
    b"R0>JNifh-gHda0;tSd{_x$S*ov|Ek1tJ!-~IbbBt$iu5K%Lkt}Y^aeLcAbY!<F0SpcbWoiE>RFEBQwimnkKXeW7Dku5cqJK6AM*c"
    b"068z2U-r!kQe{5i@f+gTBU<mgcmanYYRett74doA<0~{UK|Xip&%GT0<jrrFcfj2(m&CrIQgrFfjR)U>T7zEaRAA!SS^omS!5K1-"
    b"9HL%T<I)Rv7XFhrGfpnwcJSU{HCr+Zi26(Kel?@x1^PAimpgQcTqOku>oy+zXywdo*?8$LfQP(;L2g?~2E?7-wkN*3)ZZr*-F`&I"
    b"4RhBkL9I%B_gTiKu>@-QaMU&_eYK4#rWTs0u(C}YYi(5nIEm=GZZX3IJ@(-wZ=-QXsT9q=`l{4?<(FYG_jvw&Vz5v*UTO)R1z=wz"
    b"wL#q~>4_}tw}3>rYSa=1VO6Nyz4Mf6qo@ge6lm8#E8ouj80TI<JoReMcQ_AzxLl#;*_#93_V%iuTM^(5VU1?q4qat{L^%`s{;F}Y"
    b"z`p<jPewMqGSFZ`Tp1xcph};Oo{$r%0<`l$TBHz^N^F61`MkUf(9XyG;N0?+Q*8T$iaF><^@X_50ou24LRdEOTilPxpFc#wTz>!a"
    b"%3G;&q58&~N&Z4BHD>}X$Oo%%hW9OrM#Qtw`!ik0iKl<TcInay?Mq0bC*H{4{Pu2nKVx{IEbwl0c6v!qUKHJ0sSbXi+fkIQmLIsZ"
    b"d?ZTXtWSW~4geY8e28EY$H7y@SVH+1oy$x6eQz)X$p<jZl*sV6zy6Cch7DwNFRxhS>cUJ%zH8L0mbK%oCguweU_gGcL101M;ixyT"
    b"L0|!FZrb(MzI|XF>Lo7w-}X+qKyJNVqp6B_NB#Fb`<wpp=p7VqShdufcRdoSpeajL8eNP!r}pv12n{_O2dU?${qr8auv$&MQ}0mj"
    b"%XCV0b=SxM*K5Det*v0DYEu_**U)7MZCn)f01W`SjsOXkz#r`HKKdX0>f8%%J=hly)gZjxB?+avxLfQV`w`tYaU}qDj8{kV+m#>P"
    b"5ww!ktit5O+#6@_{!%s`BIE2mKd#Y-9|w`^<30<*>I+<4GCQ!Z2B(Muswa<+RlL7(freMz;C}ahHvmGqJAK@JsDscF`d+kazBu^?"
    b"NUJT3TA;eyY#mM-)4lrPc)#U&j^(yo=kTyuJJ>%stUEPtZ#<n^mUnnK_V%WA&#JYW*7V?DJeeL$n+J9Cg?^g~5D$!3M!jY=#UFaz"
    b"KR@n$t4h=@S?0w_e{l9qXV9|;J$Mm%*zpD6e<?Jv^LG9FYU%sQkJe9R#NqFeDt-S?CbEmwe)+|5XYe(S;q%(KZdo<+#bxKbN0ah-"
    b"ecx&{_QezX4L_SU>P>hy!c!3+G_A>@3)S8X1cI8Md(N~m9mAlmM!jQta_ElhZqs~mG3cDX?a`y@bUbYxnlA>T$aLIl?jM*$wE>A}"
    b"iOvS^dkxEeZ?){<s52NH8G$6TFcKe+RlaB2Ar753E}F7>^9f!vyxKuZOQ^P5PInIQ$&1fE`%G?lNo{vryoaCoczup{^8g-*?HtHP"
    b"^~H;Uw~BxO--i!g!!k-8Ajx;$j#aH`)cWzx^JaYZp*p62)<NKSw})rLi;->v@KCP;XCtl@cgf5)^dt9~?`4IZZ$$R6P-p3&xXnl2"
    b"GJ4S;b_@~^fM=dBQ8^B*M&|+O+#HX0;@}p*kdQrqFcgjrc3?Ckw0UGR1iXs{`bs(sW{&{EF1FxIoCS>RRYllv2Fp93tT?&M&EOUq"
    b"dN5;w8|?}^Awa_62v@3lKarLV?p+X&*(jPg&>X{g=&+aqXKWSM;)SH?{6{}N92dziT0y82gdYit|GYrh;$>(43~ME<i2$L5!8<(~"
    b"_Wy|=b(-)5nYg%=MWyJOD#kUx?O(>l4r=O|DrWIBG_zturOU3YeozBEroI|o*o?4<V}Ir^pIN>c@Ld;MQK~EQ-V>}GJe~u8;LM3("
    b"!&!scAzGd|{_+m*Sf7nYAMH1cdTU22cxZCzf?T#bTn39bv<gC&DrmH?-A1~ACm|e^6=QI5rlAe7uB%8OXatZKs5>HrfYukH;r~Ic"
    b"PYKrNFWy{OmvV=WwcRx!9+~^V`}YVr5c&<QI56e$Z@%)3e~WA0Bh;JHgN3UXroP$ElAeM5a30J(Q4eoqGmrU_7w>mth@nS4bv;{e"
    b"ED21O5UuMkBM?aK_-^!wu0-_$dH1oRR9oY})m^%+ET{5HrEY0cMffU}dSizV4a?I_4N52|(cmfuTJ_M^va$0O^)*IJI1usp))9{A"
    b"=Rd{7D_V{57U>o5{8uq)L?j7U^GLZe0NsgA=%oRRGf&)$vkh~Ii03}Lz;8RQyFxl82oO<K1ShC6P(g1t71fvu3e$>6IT8riRpT3v"
    b"ofSgw2hWWi5T+g=TIi8-SP^mR+k@lJ$h#t#6EqsTv<ab|CufTOlJxn<w!FEOmuevHkmVFeADTHbnq6@PQC_`)MW29xgO+Toxr_EI"
    b"cX+K<F-mvFS6><RMj3wY>zWQ(1Dj~%8R+JaA`_pXmI!wA?F#R)LeKTcC8c5QfWWHHopz(0YOY3e&K(uXoe~_7R>f$Qx9!Q*+($nI"
    b"B!JMmguYWFT$)E~+plNT@7$NTAB|K$s4rweLesflraQ|_5r71xV7m9#nULoVhwo)zH;nxWoB~O^k4gLK<pga`!%0%h^0{$AhppOZ"
    b"iqx<S$tNka27`M#s8*jq9tN4^16n!aQAqZO##3$gsb0;W5}2(ftyW1Ol2s;UPvTjPrlXvLNn2yn;C-vfW{REDtK2mN?jyO1R>3MJ"
    b"F{+tGs$YdzR&J*lFX(zYjU008Svk0pgK<rs(n9q4y-_F81)3yo9|rQfb|A7;4<hZpnbj{Z6146Qh--kDB|+jE<UyceRB;#j>>eWT"
    b"JoO$t`jh3|?u?XnV&#GbUG8YKbe}0HZ*h8>+T~$X*I%LTN_%JN@2r~kZrVsxvtlv~qZa)jBzS7<SCAW|e_K=CXUV%olO?>J7hY4d"
    b"bln!!sx>NX$dX$Zhfq}CqMEJTn!@@bTNMfUQ=?JX*t%-_4c#iDI~*i$xlv67tQ5^U5e2$+l|&AH+($+U_c_#j>X)m9<0Uk2&?xJI"
    b"u(SFwe>SOawP|)pvS`+Bws1q7p}sI$El}P-g)X;%{sR{I5AcK7(Ig}tCA62g0ts_=<F-3dO&DxIqm<}CnLHT6itL4ST%CGL_fFZy"
    b"kCBxIQK>>~v*h-cD<F^8#0J7YH;VB)CudZGU<kJav=||Iz<UmWxWEE?<kJQG-;VNFP^P+QJnrJ@lAhzNcw(OU5p4L|dCEi*WUAOh"
    b"W8s!HxL+Dd-otAs*LZCpsZ$SM8&de&qWP=2;<6L%^XP-sGV&+L0q(eW{sI9X<@77znKla^(H?RYkuiH|;S#zMyp-P^dSpRiATcTO"
    b"$OubnZ72ZsW4_V9y-PyJ(HFKLfRwPAf9A?xehCbHIkqr_51d)NE7&8gM}Ke<(mrWxW>L9C@WhdY0Z!AA@iHP5#d!c=x@VdcT3L~C"
    b"hL&2BV{(Sjgk#qFG4qYmsQ0u8kk44&h2+r8qJSBpR$?X2dZ|SZgJs|bGa-X8XyXn}M^w$fLb>&o0V0M++6E*~RimH50ZkzGBO$Aj"
    b"U^GFu>*PKwOBD$2py#ACL?UxSV!(ZB+h`qP+a;7_=;B9gR5Y_o%V-t0+qY-IZ5u^3cJE%Q-x}3NaA@CM5#PuVkiN1sV$eJB7@j06"
    b"+NvEqTjlpu8PztFQQu$0BNO+~Vq|P@D2IVZc}$2<T-J95y;kgBU9wf;KC32fFj4S?Z}FgZ1l$}Nn}f3#tL08G-5Cd~`6LofIEJ{^"
    b"Ff&_7%_8hKZaW?+?Zi(UrI;K;^j}RD0}yrNUSxb<*-p5v)|ttH@=r`v7xS84Hz9>1>aab#8YIrUQkYc?sT0fLzf&-ky`?!YD@L+E"
    b"!j2MXPpMQ#LR8{~eq|g0S=a$#BxUI&=ALTB;=?8?wSiKRItw;0xgEup_z7aA`kkg&a>;2=tY336+C1gT?|}en;khfhGhKiH@#fYL"
    b"plD@P;jDA+uUpjhc=!nj_RViYu-_Gr*q`bX5Q&(yx%X(xGs3=ifW?@58n1>&oA~-_Bk4yBgQDu>yn=qO7HH()+zajM7si~g6*56S"
    b"kh`P6BBbJ-I-%h_I?sxq<LY=T4?U{(#AQI7O*VAyDONxm?G5=;p@&G8+h|%7TXwoLbR415JPuds4v2Z-k})?OA5lb<6r7TBAy({O"
    b"xso7SO1Y2EB?V(z#!tB=%@KfxS%q1!`8X(X<5~WslsY~2)luK{B~stYT%nEsl(ora4|4rZK{syTGSU%mHMjLkE1nZ}9krF-h!KZg"
    b"y{ZT;xwl|-H?)K{-4&%vrNVf(iz~w5_yR(QClt)_B1v~28};uJFvzXw&{TOr7+IwLM-SW;t5rS8;=wZR;+lzzj->aiLS?#+;wgKP"
    b"J8(o~2XNR$e?T#T@-hm2oPbqK1q>iCC9is0HD=EJc;XxtyBV^BVfhQgUvhv5ZXR~F7qL?<nfL4>t11n1fUdya#_MknB`tTh!plj*"
    b"ZVJb<@@Grfj$+RFo=r@W6nl_7)`{D}MZ_<4jN^p=rP*`cpibvz$Eyk2;MJ?uy0{+~!nyKMof0mP2WEm2XU-lf){d|4s{9SDd{#5B"
    b"WD1@<Lu>m~tT^69u{_+9oHXAX39i50u2t*RdNRa|nTma(ZeZIPR1w+$T&vh27!Or?oO2(&Z@;-3+MTQ8{^&?<5s-mNgqW^o1c|Mz"
    b"@H$pw`9C+LZKJrICA~Sh;_}TeUi8g&+!@I>{ygbFE`^_}*mmN?5G|>YHSzUS`i-hWbSSq<=FMt8hat2J4=FyMbjp|NSc3i~J5WwG"
    b"p1U+;OrNGgtn*P<YC`Uc$6HH0R%5D31W!<jEYG2w!u7jAXF}!`;(=neRV5Yy+#sB!s%1E(S5iu+OS*DCM_<r~3^0a7|7I90^5$ki"
    b"oV5G#-8WDU$$5Th#E)NVrzP|t_s%2!sM9nFPCb1cAF_EG`xMUo{Y8fC;?aucEZI6tU>+}x3iNb6F0A9wlhgCLF`&vu=Va6yz%i!L"
    b"7J_m_bOHk^;X&yvm)`wCSe?R}r(n4=2aX(aMH1pIDYHB{lHFyLyeBFe?>2%(n(q8wl0q?}{6^M4X9e>RB3@cy5Kxhp1{GnSP!aY8"
    b"NMb6?JsIYktK+x5ky(k!)Z-mm-UuMDQJ51`-67VG=`FB<#m6pQJ_uI0omKEwlsZy=)?NQIoMidj09(t@S;XDLp6AE0DrJPEO3q1M"
    b"bb*%#alK@QpU;hs5NUQVpD!AsBGw?*Y!L!K;-YE;SyjFw6`uMzpb`-ZNdxXhuCt&xhIksIb+Cg*1{8QvTn4xy9O2dcG3AJjxpXyV"
    b"ZkW#?^e{Z)l1eY5vJfV7>z0<!3$KL2W!1LPCBn8dvZh`heKBxB*Gk+ttyGHQ!{~Mq(rhD&R`={o<)QlAkP$P;$gOBP*79}8)?=Fs"
    b"w02?P8Msv-aA64_!?v2ha)drDFYGORm?9Tw?=L;^bya>F&Qy32TgD5Erls$GU{g0`Vog>jDawc>!bPm%pai9QhOONa^>fj<n4qA-"
    b"Tm^fmP-r(?*ks?J^aov4Nd)G#9<KscTuvnKVSq}r<1NV+l&aAEth9Ps*FT+50ifgl``+MfIv9l-LcF{}gCKk8C(O@QAm6b-8<}f{"
    b"x0!vzPc9LQ34SpF+e~hL&0Hks<Bb&c_(Fg!>O3c$`DoQnVW?hCq@XTTNb2m#tbTTi@bkHG+1*t)hSA(vM0Wx52s2Xik~L<unofZn"
    b"Qrti`=z~?5O<*HDcqw2Y$KW+BvJsPsFRXBts9wxa0LO2`E~C&+DZ$`6$+jQeq_AhIDyBJ$^))d%o@$j4T0r_cEM>_&A=6`Fgv&gH"
    b"jB^+-rG6QHWMtvRA5%_J`(+f5yIoBB`4giDoJmL_#Q3j|8aHL}P|X89%<(49B2h-LLa*M`GNyOYGM2Ye;@)*qAj?^BRWr@=t*<Ip"
    b"T+|jzE=vCW)*RR;52=_~d(AEEKL`ehsY{`N_Vkl*K&?#z2XsMRTMjj)Vl@QWUHp1-YHVJR%PyQBz_H!Z(cmnZgL*m9O!ZMKk1irg"
    b"*(UDrx0~3wU;2=?nnj8cVX&XVV;IbDV`~lyLk#qoafeJzmv;`D%A@Nbj!L3alC%mNn%EVNyv?%{>{N_#JgXF1530eiZp->Wp043Z"
    b"HZBwfn8rmM=UYJj+TE19fNbufCT7zvLNl0kI|)B#V(BZHg^!mPnyomMan5SuC%d9}fhES=)<&A0rnqXxv^+uSNd80faiM|VQdzYY"
    b"C^0%wPFZS9i+-vjv??w-QxfC+gFa3XnM}0U&glje$jn7aZ&D&kIayzqUxgBjIzm^|IXy{pssax;ait~k4R(=fmW|iYH{+jU{E(gq"
    b"fMc6TZ*qj0iKryUCa!yw=K;op6r8#IOJY1lpcCqYGG=a&!TI1>E#dQ;y<LeVOjeY)DIzn6;J2Dz`)>@D2jUCzQ&u`=6%C%8+_X?E"
    b"JRfbL)Q@Gs*J9T$V30G6x&u#0Q62jwX;64|+Od>FGt^cywQ$>c7@`A^J|1lymn0KSn^Jt$tQwTMSPSgS%ircd6>UM<@z+Z6E^BAk"
    b"Id_}2^&geAdq^99%e&5e*SFsJvAFTG=UzZAeY^&?P>aVGQWbgqk<cuE_St6_=;#jYe|!)QP%|RLG5tK`#U#lXp;7o*b_mwZ`b0B&"
    b"C^2><UX2%FfT~K0FguULuS~gTS>QQ-=iX1+*Yv2$?i+X%R?MAyvtlm%1^g?T)$oZv=FZN<kFfL(l-mIg0Ij+?0x#4`ToP%K53z6U"
    b"xQ`SZ6#7tcodvpr*uiSKSS|TB8iV|ZZ~napZ`$>PT7pa=lqzpXw7}f<MoZ{=#K?qN7o%Meyl4q5W_Z1WF`kcZ%Bg9jE4R6f=5M>`"
    b"nkWP2av*|s=8{<4Y;L&NtkAI`qPXg$hQU^C8-o$pcGV3Q&!w_5;X4t&O+2{x3Q}O=0=@SbmtnwoYitufkNtUxLa8f+eJ=(@D!0`F"
    b"zlJjQ4|zE{&o~7AZg@tCL+D;O_Pr!{ZydZ$Ll!*<X3?&=W12qN{{3wg_9T%jcFdIb%T<i)%vvps)hsOjlKD=)NM<dWQ($AqSom|a"
    b"VkHI8&TSA(M6}^ui~&bZM!DCzdH@HQii%O9_{WtvO-osszU@Izzhp+7rVW3r3&@;Y7IOqhhAyBOuT~~v@Qfn@8@Njkxcra*W*iu2"
    b"eh}XYV?)<R%^TtcO`I}wLo>bk&hq1bTMCaU&QD;J&=K5s?@-e*|Jz^x6}5DL7RG9>mKlqeMZ@>b514}D-k%3}2}zx3-f-ak>pkAf"
    b"q{VpRaM4(X!bVep)=|BAQ?5n}Sj5uU{2oJ`*UQ(n8-3z2d{~3#6FAK;jk>kZp}t7vsl(2s9Z8LMNM+;XGyr{WbcWr2-z;k#MJ7*!"
    b"S``^POv<exN;0O~?Br09*sgvniwnwn<c7pJazK>T9D_#KsP!$GU-hAFo-7!+2vVdfi$<V&rLexLy;nO>sF3I#;)9imnVp)NQxJGo"
    b"-YSF>N8kh!rH{WLRf6vxK!`C7(eQO@%rYO0MkO{kHd$$Og0d39xRW!?bBAFos_?a8G2R?mt(&B6bZY2W?GNp|soc;vpelfCY8K??"
    b"(?XyZbO|QqsGv`(mfj=zaI5~rvy|+P47#3*xK4|ZiMTF~UF5u9PO2|!7C8x(^c^ggII@{W0)vTsxL%?n_6CUrX!2XPfc3@L8|=;`"
    b"yVN%HAPo8mMNx84RS6uT$x&XIu2eWe4^zEe7Aq)vCn-dQqfzhlB+XsKLu-q_vXgE8BTTszdS>fOT&8mA%?yhq@TYA`c2?V(8DLmm"
    b"z=$iz<%Yh{8ns2niLADTUfY~x0%owSuSO+4;o9b9XE@B63vrJ~vCe@h3LQi@<~J*`Z!^0!w^KpD<%fcW%i9*|-^`(O6r_}6v*2if"
    b"dw_+vtYm%?#5wPvR-4ui_a>g#I^1hIje}`x&l=apliC41sqcBt82A~-6aY^8r@iye8AYSuI2j_!3+0a!g$BLTUQV2lTYq`C8gqmY"
    b"C;W4Cu*Y#iLT?7rgct3~C_uXp2z3|J-6UHT@Za>$wKyWJ!|}A%a1UBz=U~6#9@d;aZ|qLS-n3q8jwk#3wS8-^(b%g)sY%nCPA7+$"
    b"qOUO>A5Qir`z_h)f9!Yl=p@cwt>!hSUVVB96VsSXyz!npKC}*}lkvfReXrR(+#9=AYp=1_s<{Va$AV7Onuql%;DlF`P%&&y47JvB"
    b"EpM-m3HGK3b*OV#8}HXz^+xMpT*LS$j<tX2O%A7r`-d&3IklROTc3=ZEdaXLbjNBLI+)$%JNx9cGkmAPuOC=$1Nv1zXw_=&#HvG2"
    b"t$MTWy57_pyL)?wlhzmpZh6hUJ*RoFx8G<&)qT$zTl)tGYAyuaRM3WaL>DI~!`_JA?WJD9O1-6UJp0W?EAgVwI49ylNQ~^C*=L=%"
    b"eT)JzHbIbs2lemO^bJQB-LLJ_?lI}Rm?xS(Rw=j;#ymAlt5$FBST(DKY!6@+P+@%xDi}qL2T@Zv8fVEd+D4{|L_KY^uc_;@z8)f@"
    b"8N+>h)wf6ev);fSb~~r|x?#O|d(|6`Y!!0m>;CyMrI|Fn*%Zg%E>>_Zm~>BjAK+gUGF0XS!vyKv{Q%%$aL{uM!_*_56}AG!F=Flw"
    b"$WUo&{)j)0Y6s(=%<H40ojUM+7Kd4(04GZCi5Xp_!yE2H>^&uLu{kba$yqD}(;%{6;RE3HU>2Gi4#>+exDB2Adv!txJ{A~cfiWsm"
    b"20Eg&k%Cr{dlKnOprvb^>?3Ro24Dg!x>Wh*NV})S-^L>x7PvLt(5v@&$RmdX%+tqT?om9r^%ynwF#L$l)kh$u$j<*`=hS$rk-^Y>"
    b"vXb7j>_bDL{kS(@eT4zM*)RM{3>Hrj`qVr2dZjph<VR+u2z;V2d(SeUdOh{7&VU*clA0A2mYl74EIm-Wc(>Cw_#Izzi`bI9D`W2*"
    b"0goJpU<HuP7bS%NMX0c&JD=w>m6+irZ_-JP;~95B7!kvn!k1(omF+escQ8j##*(nZ`1DOl%%{k}p|mXI&w#FWota>G(9{-%WA@3H"
    b"A&??p2GrnUx{e3IS1C<YgqGN)6qQSaLB9<B2b9(YJc^V&UpoHW3y*-9-TJ_o0Bzraom#<8vSI7YpJOau%wq(r5MOQx?nhWS;UcBm"
    b"hDmC~SO=A*Y^YT|N+ea(5g?`jZ6i(9cQOl-r^zW0sFjeB!~{9p3(SKWPq}6oUBqc)FZEH-81p9NNE`S~oTslUIrJ?C(I-49=qpIc"
    b"OAyyS{^Du9R$H!+=&GV@<E(^p^Lrp3rtvBd`>|eihLQ41=_4G3QLdTs%Om)eB=awaLPi$xtXC8}Z_?T83auOv<t(SFeFS5@NfxT$"
    b"0PF-8o_M{k39Lyo)Rrh((Ryy<)@3DRLi40DM-{Q#+DB0jjdy2=ly|S4WhvHz(-*w0$LGzVA7jh~2K-Pmxyq*LL|jgDwOb%F=I4r4"
    b"3`nwPj<HycWyDTF9zEQ)D!gL~T`MwOS3*~b*}3Ahk2DG>Rb?Twlt3+035q1a7Oh(BtDTHTkk`7>l<IRRQciI~!kc);V(DUw8H2*V"
    b"WyVB~GTM3+xs_#a+F`?EDT9B(GWcS)ifCIhSs;Wowc`Y@%IW4;B&BvgaKbe{QzDg$l~VW$Sr|md0OP@HMxCFdXEsF$mrfRr8wPkc"
    b"F_V$@r~wasgd)u)2S_)?ZLJp3uUI3q9i<X%CqdCrS`$tv!fRqHaN+#DkS8^5U|^WMPelA!0~0#)LS}VipBpI^IZPHJwg{&+rnH1p"
    b"_GThZTqNwq6=gQ!g+6EWw@T(QXwXo~^8F$JIUVCv`Z{w6=NuGiN$qB>(u$6ioGgKHD!{auyGgx`{))u=B@TO>g#2mM=|sL3g(-0{"
    b"jZP|WEKBp0)IXU6sFHiKY)|nM`C;2R3K*%c;cMi!32W5vVj|eOtzj$d;hZBjS7(&qnl);yZkjHb<-p{=TCD3hu;JKyf{iUOmPrW4"
    b"Z^bN}!re-y(L}Xky=CB~IN-4s;zKdR|2XQrwXZsZQ6g?+lf8)sy{lpG7$)#-9|QZ6G+Yt|Dx%~8x}H*!9E+dTYmKIQ)|AionrqmD"
    b"l1Q>6%1+|?o_ywQs&A1;E`4dZqJC38Yc?h|VVsZ}6J9~XuznP-7Dtr5jZ&%L>0Y6qcy*kf2`$}nEUd?M%0FpQB9ieh#ERoxEAX_g"
    b"GxNx63bB~grtS3RuTYjqd*)8sDSe9`4P&+N!V=oZi`L@vi`>f-6f5~EZW`XlKaz!H7mT**O|k$D2;K^m9pO*%!-(3=a!yemJ5<nq"
    b"C5v%#6C3Y9@#LZesS}J|QMz}YppWf_RnDz(Oa2^jB+29;A~*rOxeYsLo?nXhJ5mJPKbpZ(s>EZs9)dF0DFVO+q{e$qLEO<8{Wo0%"
    b"*onR|JnapwTB~b}$iA*#KjIXvJCue|*qZ?&IuyMhGqxh{fV6{iwZ@D92HL~u)Y8)kz0pgUsDmPQS-h)i%?jxu_*b3Y?M>D*|FlKx"
    b"4i<F<7|SA{2Wj^?8a0xs=-M2;zud3YEc2$S^8H+62s-Ly89A|}6Wr%Uw=-(B>J3Axwh(XLuKbCIUJ%G+%{j{za0nj^-sL!F?~c#<"
    b"#sd@!wwMi%Ixc9;-XZ-Gv$0=G{Ic|4Zk>MB*A2K&z2ADgRCO_%*&_7Ub?pY^&Q|uly9$Z(m2RSmm*Z9RY-0%BS@t~~wUgk{zIUPz"
    b"Hq57LLtad&g0t1VgLl1|QZX514-=ppcC_#XF{JTOfCSuYdE_ivD^)(N1<Bv!D((wFVOKbtJu<#(8;x3WH85|6idcf>=|Re!LdN${"
    b"G%@2(o|u~)s#Bt5qM=vC>mm{dN}(zA=HFM1`uD(PmHy#qeqGx+ym?*z2eZOGgL$oDDz-%_&%n9xgEK%aGLU)^kZfj^b%PLd)lN=E"
    b"yyCh`5ihr9<H}3WuBQV!(P_XwESb`PQt9)f95+WHHf%luM0+2+XAQmxq=?gu_p5_0aCpbPVHGtxSW?F(4milmiiCo)tYr_SvKoH!"
    b"d6iG7+<0d>=S8ZrZ~~2E?rF6-|A!niI(SjP^jxq`ByyP<B5AGOMiQvpW&|fO0U8vUJ~s^}hmIu<VCrg&T5{LKWi|mw&Xm5#wO-_Q"
    b"59_OKpPb#|Mg@N4t;ix+U~;z<9neeS3?kvEXG^dnLCNHjrsQ&Kl}zh8HY3@NLV?K26PWfv*0WmOb4Z?a2OGgFJWY#1XBi2#s6&0Y"
    b"4<;%Ulg6RpaUf@bHzN=2%e)gqU!1%HMXn7#%9;4&*;GoLXLy9jkhJx^{JI547v|sLBRh{SE4D1#9^L#*DA{YKe|Q~3SzqY}4_l^t"
    b"okl8|l#E9x4a-S~1vAgFq&Xc>83$IvEEl*M<+A3|jSp#!g-dr*7pCA4L8q03Uj-8@2h~=7<JMks9@RYkF&$=ln_0#W?P>*n&2kq5"
    b"%plrpquy*K=?0H{3uK}(Q|TKCnsfv9J-W`6^2!x$t|Wz)dl)LKQ1LrtO04_or)mmZAeLQiY$07_w{|uIFD3V4As+<G)k2_d9IKv~"
    b"nOzJ5DUwb`C?26Z1zyu?kXTRUvOf+5^{N`Zkb*l2^$yLhJM)}SXbB}qbVIJ{XsE)vv9h4vV029ExS05+1eijnRy_z|vd+4;>#p85"
    b"#RsmnDx9f;`0e^ZZIAfwW**y}mh@6#_+~jRS_fK-^l;Bjk5&N`IWy{oO=l#)ZF*2k_8=P}zNjm;R>7uB$g_!KTlHey@Y3TaK&fZx"
    b"k@C!~?T;eVg<!TAO_GP$JRHE6{H|{i!Y?DNXMu?0Bh^pcLSU<I)|%U_WZu~G7<|?NQ^>Fr)DmFqzc?CneA&S|B-s&Vik=93pN9Ww"
    b"ura!}3NeVre**ansPSzy^><=gwF6Xj4LPQ&_xFBaqw3j{Y&Ko2a`c!sL5xA@4m%1eNBrBM?+_nMk<PY%CednBbgC@`*{P42ipV5!"
    b"a53t2F=e%V+8K4<*%#-h-<jnNhY5%FEnpI5L`4yWFh4F6$vP-o<;9|vq~|4<*|f4UvOUyX&1J~zc!?>E6Lna_n9mK;6dLR=MmtaV"
    b"^UE+}li=Q;OMeM<)iS}`2s5H6L5brj85l~K#U-OS(L?K?_yDq5!W6Tco>%Huf-}q5z9gC}w2X=G$dX;j;pWpY(j=d~^VgE7?0UsZ"
    b"gLW$7!ZM2Q56q0(L-g#mz?rXNxtOo?wxcZ~2xofpCnMG7?tamYcztoWnftRu@Z_A^wY1iICl9@gP&^LnAw#FD%sFZ*)oo!q{RZP$"
    b"%8o9cziSa_H#yB2(>gH=gZH+I2%kVW{l#nfD~o0tZxJtOvTo9h@>i}dhF;ygtYU5m)|*vST}#@SuF<~*Vd65BfCs2@#1Jc$M;Pjj"
    b"HH0B%-s9L@8ETNBKnE!bgpboR|7Dv?*4MNybpjg*5*rx^A5~1MiypCpLIAG9f-N5dR(IptL==q_keM@D3GQV*O~tFV%+y(Kt(L(s"
    b"MVJbR5)ZGIuEvvsSyr||x}I<iF&s{lBE}jp5@McTH^BJ)C^Nx`({zpHY8A>@sU6S^v}nihh!4^u#!sH+JQhm1Z=A?wnqOD4Hw<G3"
    b"Vd!kl8u(kQb9H@v+_&(-UNx*z3ZHWOCIMtRmIFC=qbDx1GB}pAJqUWv^)2adRUag6N$(=`?Iia!R(P&E+S@tfPh+y&2&l))Yy`Z*"
    b"&Zr-=8dI%f|J;_=z|B}WREm#((Nd1iUjX={1d!Gs<xM@;*@`dT$O!YqeJV4IRL0CsDyhdLr@R$R=BDLApt$L)^Zwc8Y45CeJ_2kZ"
    b"w{tSg*VyU2lS{-qkB_dGQR3t(?o!Dl+%;qFgvUZ5q}Gm><3S7IKw__^2#!`DZiUZjEq?~1Ww~;y$hAp_78$PnXri527|do~XdYpd"
    b"w52z*Z@sw}`mW7JBsQOMl=5Z@=wL5{#rnlCpZo=dJ4cYQ4~OuXu$h_RcYE>$g=!%l^N17<KdA;dRV??M!bIF?1JcnqWiA7US1A?s"
    b"T1;255yri@bU1hUtAs^H;#vv=3StOC{nklx+87XAI4)D{YTdE{ezuz1icB%e$%O4}PeGux^GY+rARNMo)?yGu2hEgCttoOyr3^<h"
    b"7eH!$G~=T@OBKybMYelwDhn+0Mzd9sU&<*7oWiqYO|z1P*hoy6iOQBzMJOnM?NL~viBfl{CHEtn!qbo!Ln>8E_LLyQGE}o}=Vz40"
    b"Nx~2b6|n;`LkcL8j{nhMRar7f=9X-H%A+Y2!8q=I0z~}yb(~Hk$HYgYH@3(xDrSl!sV>}vVtPnMXKuKx@wIQSI+W5nY`gAga5@|f"
    b"lM93~3ea*b!B-Nq#!1$IcbwGr8%JcK8HJBNKdj_ksAX0@qp}pMLb;=w>9tZgFGs4zs3*KZ4V9!8xL4EZhcX0MRH4FYA}nnqfgZL^"
    b"GT@VW*Yr4%@;*VC4GLpjcJ{>(2xN2ExjHT+$Xl2*CT7nT>43aRJ7;Q(TA_~em1kR_m3D_Ci3a^ZPggxSZ>ol%ECnsG4FR>+HsALL"
    b"qpQxT-Fe?Ry*L*heCHP<yZc@Dv}bp^-K#-o)GM4EEj_U%(-X(NNn1D+K|xy-lHMh_c6`Z>a8gz#g_cqG-h3sl*i#UKXaaTTQ~wr7"
    b"Ml-7eR0kkpDmh$h9#kd77>tu!c&Jg#+qQ8De^g;^gVIvq>niYS^O6~kO^WG?rDDua9iAyW{-h%p*5t%ZdJqr1<0~iZV6{U$b2jT^"
    b"NSc16LbG(C_$;`+bV6WdO7BKzr~EaxogJWx2{o(ed$O2m0WFY!!HI}CsxazwfKFm!G>*jbR4vSDw$2Ju$ep%(=Y*j*jZ)d`Xvw)*"
    b"6mZbMK()bH+?aeXom)YR;9CWq9K$HZqByq{I?OTi^atwE9dv@O|B<&RD9kqCbL7j+j3z@1-hzcFOm9ZIO0*%T653gXGqh7*;4)NK"
    b"^FOc9HV45Z)u+<ucF@xdq9mBSi#wXKDx7n1DX|@>DcfaCC@la771kpv;OU-=EoH4xb?SK&s;eTHtd`TA17=(oGvJC%O5UK&&4SX)"
    b"b1)TVxu|U&$0NG)D2X;`2xOwv=D<Y;XRayb&jv137_1g0*f<sGv>>oaONEZ%F@%G@4U-@5Z{;IQ8q?e+Qe~;<dENo%us<fLSTN3N"
    b"8H9fH@fY^4!$ACA_~5O=*h@r$7ZEPBhyh1w0+)$UkRTO!7QT_83tlU@GLjgFji32&0K#m;B%tjao`yOF5@QsnUyP~ZL3O}?xjH)_"
    b"M(rQXD;U*I2LvXPXM`8t&e)r~ce^zVvJ~sif6_>53OM{E`YL`ig`>b*dqi%5zAu8guDh9v^e)N$6wWyOk1UT{85g~r*j?}>o^owY"
    b"liLavB8w$)Q(1Vq_17iQp#D}-_ed*__e!RSAh81!+gnCe4m7cX2}PL{W)x#i;0_DMKTxdY`~rG<vy6I6A4Fak9v>g8C{wt|l8NRL"
    b"zstFi9h0M?^HFpDGk5PfM8@=S_o2RnQnVNCn#o1rsuAqbdrBV7@it5;Jj#x5;mkJhCVnVvGsrVrY%~#yO726Akc;V~*qLHs=|rYo"
    b"K}WIPQ@qg;HOhFwgN3&76aM(i?Bg$Z%-vExa(0A!2xhB$f9|cG3_x{syW@Qs_tVQdyo%NnX?_*!CMmnvz%%dGanW8aN%vDkAVD%J"
    b"6i=*we%$+3(1HY&zE096;G#-|KxhvxF-f$F)YReiOjau2$j-}d^O^;ypW%+PlKygV@fNQ~*kcckbLPbHe_==}j{bd;&=R*b1AY+~"
    b"o$_dTv*)TjxOj<)tFvtcV%sQ`M8WLA1D1qKNMg*ts+5^5DwRdxIeG?iGxWAp&QN91#;ziKYE?u~dr=O%02}WfGaTg?=E+e970^q-"
    b"5mg|45D@{}aJ(_s#N2511o)&g$lj8*#R7T0tp%0Izg4Rvqgl!LZ^cKy8f44?$nnHF7~!4EKC)(A1*uB41OJcfum`WGf<CVs4u1L5"
    b"SjL+jPW-uNkUJpKmI+0?b5=mrkV!y85k-qW7l8=Tv6TZkECa*gXo80H=8FOYqZFd@<XMZ798vg46=0B}q9-S?ZPa4}L~V?zpit(`"
    b"*1nG-Vh^x7-0xIeHy~!=$6xpf@H?c(i|N@km`#Y?%p(C>iR%3a+-<zKBI&S>+tLm`Xwm}S&$T7g-I(d&iR~<dd*3xMSCUjR&pEQN"
    b"YPD({2Q)Wu3O}guY-$q<hhP!J6airq`m=xoMNTIbdL4vLh=f-bg@Hu)y#y_`F_j1RwOpa_x#%cfm2K^4-s9Ef{X$GxBCiGUO+i$h"
    b"PKZ^)R?SB#jwa8esYnnTZ?5>w6i%VLl-V{yjh^Rj30~tg20FtOVD>Cx@k?ryoSFnyK$N4yeD<7>zn~s527;ohx+&=eimi~^eb7oI"
    b"WCYPrOoLuv>|F91_vR~O>|vsF%KwP0%?=qLU|J_VsW*8pExl0K?}JE!*(bli7`zvwcm4CXz|n@BMG|;1GQ@(NDB>h9J(*XB%)3Nd"
    b"NdUEyY5G7&uL7(KN+rU#*?@{zk`5{0e^6*vVzkO@$-9V#K?<EJodUhm%o$@uUXX;~u%!!~NU`T^Ol?9PWY+YOqM$fS&J$2(0Wj@;"
    b"g@WWOwTA)*u*P1P0$0-OsE|t?36=xcry=pv7!v;mU<BZ-cYbBR9b8;pqUY>2RV|tC>E7L^-0dz@y;k_qlP^y%PmnXE8+v=TAi=x?"
    b"3={snn9|R~y|Z_J!7mN@rQQ->4)L$1bvj3$k;Fv_SV)fobghC$>=nHm-(8L`L!%qah6@KPJTJzJ&~`CAH^6eMMypm=-}h^Ws)MO!"
    b"g&7XDiT6O<nzgqF_zmyhYVU7T?{zqDv~uGdI0NGrxF>E!e9Hs#Ru#KV7voms>+w1$U69rnT8CWxZL8nb0sLnjB<J%qzAV=-&gEiu"
    b"TTT2k!~-oPL^omXVN>s(4Zp=-=e;5Rc{}QN@bCNX&@A7GCQ9ZIIxxfS7c7?5G)6TKY70CG7BfP5lfS}K9jT5-?+I>iNboO*mu7MR"
    b"9SlEVSQPyX_A|lI25>P?t-R{e;tuZxp@{sF#x^MYt|~j|&?TsO7x%Y;&ZlT*p^q16ckWm_b7cMvr0o*b@w?nYR#okln%q4N@dXEx"
    b">J@=m2G}h)-)ZT9ONH~ohKB{n@t!N)VX9m>{%99d7nb5D`pa7A5}Igg=koN_xD36WZs0_ORSOh##1Fg#$*+MYKwJfW71qJoIqn)*"
    b">kXzBG@XfSlP|_2{(9%%-r?Uf5H1-3PXl^!HCu)tbHI-zFp6~&Lz^ycog8ooL|eEEiaMUVbXK#r*tHH07LqKQi+dX%5<bE)1#`M0"
    b"kgx`fhxo0bzBSdiJ@u{il<IZkpt;y>)@q4X@ZrW*l5k-A_`7@iEnkO&5A)#|<6xZEV|t#V6kOq65(~?gU*GaAz0o{s;Lp9fg#iu-"
    b"i4U6Ut5uU<fpw*?S@;bNej@|F-a0z`{n{IStJ+#VskX@9dhqs*`u<&a+zp#eB7?{8`zat)<lXTAZys)mKuqp^`)(2zk|0^>{UBB8"
    b"Axu}&=!)x*AexJy@+F;t(M%0RKvKtZh7!)I$kfqwtEdV;#SY!emc4r(hdw3)39F(wKM@2cb+BL!U=;6yiR_m8akiQ*{e=v1MCZ$D"
    b"Ofgr;WIqE2Z?FXr`Sl&Jgnz-nL=@igJ#dNujlREoO$SDI6)jO~mI3C>C>H~=j{+t?DV%#EWt0~nGx22TW(XrVkmuw#IrBSjLkv-e"
    b"-}xB3e1Dc&gg2DW%7A&iy<5&{V#oBz=0`cp(NneDU>1a074`cKNC_YK%Zj%U-W}4sJUjGv;PFy8s4*r^>N^ilQvCMK9h&@TQ;<lZ"
    b"ke-E;)of<KW&$Q-MbwJo3@@M7?EpTs-vO0oQg#Of+FDzKT6sVG?!0S^pE09>YUv@e<0nO@{xJuc;BX4>F(MAeN~LG^gYT--KOS>u"
    b"HSq)7ZzxHm$9xRpVk8&|I<i)*{n5H$r7839(ODSis=F%}ma0YYc-_Fyf_b0_6)NG@4HFM)JWM6K=-?o9ma(Z56>o{VAj%~w7emZ@"
    b"X$H|mYY!KJwkzFGrs;S0*m!d)FARu;yAxacDS$L0=5y#z1OB8?1IX3HL$?`_L>4PCPs_koza(qQ-mkRLpj#T04vH0Mr5=e9Vi^jW"
    b"mnx;SMr;E?C`Be_B2lfr2hKtId5aQI=Z#S!ODJzvPS4tz55VB`Af9-E0biN0;C@{}59G<xC5>S?4xEtYcL2CV%?}r3tCGP1O!PPh"
    b"T1|!2OmyDYRcoF14fTD9IWJ}+Xl@Ec-a7a9j`83}D>CRXZ}GRl|8z+Z1>=G<5Y1+hEO}FYar5HEaqpyabvm-U7w0Gaw`j&k05tjV"
    b"2#d#3+7Wv22#M>+sG~?C<SY4Wto>qOLUMwtt%?$m#IJGUS3=;?K`36EyQ6c<M+Vl^Sz&mB9f|o|fF$5(tSLT>SwZ!SST^;G7_Ydx"
    b"<Z1YQeDv_|B;7wUWaqU_e54}tGr8f4xJlziB--&%8CUT8i=UKL!aF$9&b;}mzz8uN_(B+bh`agZnx_l~NDZ7DF34Sl5owcCaa=I-"
    b"jjg>@T?&K8C~I2E7a^tF>)MS-(nU%o%EzZ^HExu%DfcL0*cxwH+S;(;?yoV-HGW}m_$>wTI)-)wrEfGdSimJz_hvc^15iO5a4=bG"
    b"8F+fF&(2G_<HE;ft%3XCLE5~HpSNouIprn&=W7I_w-h%-iYplq1t%kJ3mC5o-an8=Dp*iTN-UxZ%w<m)TV&`Gl{HNpHfa(8#PwWs"
    b"1AhQT5%#Q<*^ks}yj)m(o_HzLWWr1tEvW~l7TkpohV*jeB1Eo73wxiPb^7Oo06_9Gc))XcBa_<TM=06|b;MLC%*aeZ5n>@$6ChY7"
    b"yvLWuk-RdrCh<T~-5>snVdm^RZBW^wa#OD@l(WCJ@s>=~mFLZ*8hH5=XA+HEaOYwi3A`j?=^=MPHFYRev2Id3#hFk%(RyZ`N+!*`"
    b"sjUh|S<P7%ZC%hwY2&iwdqWlz(d<O0moabT3G>rLlpobwG4>q#vi*)px^vqb*Y1NqpCpysc_ane$ATM|H`%&~KCqD(>ClPVBw<T1"
    b"9M~&CHHloQ!dY7nU0;uJx}kV3=zD)&!gBY{6Y2P6OH>adu%zwNc{JBBl5E7a+#pQE^!^7p)7j!6#4L=9#eIpt&0)yy^tQq=0li6V"
    b"3wd^N+&kSNV@PCa4as|>ThGK8^@bzkvNHmze_k=>cw>OZO|#e<f#c;#tH?)K4FmINpa5jC&9$&L6D{N2GxUV*4Vhyi!y+rgd5q1="
    b"*7tJ&g^<3VTYG!o&rL!ObeDaERl9@#8q#EsI5D&kkicV^Kwu(z0O|!|{SC(A5fdx5G^v6@TO)I}MIRFHr8YvmCq7><pcsFC&+NTk"
    b"AZGZv#MlWbHc`oHk|@dlU<g6&0sjUj)oRq}ANox*zgIDux*h{RP?T!HfAttt1B=p6{MFi14K+D6l_lNHgfW9k)|Xy^`v>yTxDUeT"
    b"2j6?t?qL@}r0_Pn^QUx$Ezr`~-8CBY26@5fIEt$7MUJnY;#ZHU+f*`S5zC(mghU8cF>X0UG|ubw6E@nc<z|BBJbBNUChw392}(~u"
    b"ikdZ!D}&kf4B63A1LmiGn2F_>Z5D91qW;Ni7SlFxt4)sUBAk++;E`on8{u1g<)p=9Of~StQ5`TGj)e(J)EEw+Q}xDS!4Q(o91!lb"
    b"@SkShC}76KC>jkhibFMudd|X#dZnk`-9y;f&-{mQWOuh!epxW^WUpGJw8MW6YPrSp9bmJ7>M(;CyR&X3*N9@UXc(3gB@1!iYV6Tq"
    b"0Aa)!%7|zOI57G`G0d2e&SaE<egFtOB(NtBYunG6m3R=)I)>cbqm5NRtU%l9w`Db8W5ZKp$9O6y%4J<j329#9hM-tugfK4w%L?{b"
    b"dI(lC9V09^=1ko0I%x%g1hsPe0>^;Bt;1HlFVnqi($9_iv4m8QFyGqG@o+{r@J168W;3}$8i&xW?Dj&w?MdQz^h9Y}sC$PsMMyU9"
    b"-;#wLsvj`f<}HC}gRLF_h$dqVP;8taMA3TwEWs8~8%{*zYP4iW4syKcQ~hY|<L1V!ga?g`>oc8VSrAhPEsL;rP26k(HEJA`uc>^N"
    b"%7R#oBL>vlF+#*b0RRy+hdSPB#cwwkA8W<O>x+|_E1tXAF`)*C={79GAwc1RxtkVQOQP)|l%tB=R(64I_0qSSN{{u@<8`GG36ZzK"
    b"<$lf&<EIvhXQtG`3{nWazE@E^4^CITp6yADAYpn!c^s)n<4x0!>{7Om?wvEAduZiJTRZbUSl*E>UH!n4K!_ak<^Z(SpIU;@HV^Xl"
    b"iEIk9ksZ-0;>fsx0>nzzsvps6-hNsw>xj9Kb+zsvu7P2?sfaJH>+x5MqBHPfB<diC1!&Jxwt;;X)?}=me1kp<SN+oRLv{3_$Wi(e"
    b";>$1n<;*Lo#6*Al>%T~!<^wWU6hZ@;fZ<D#wGCrJaikJ6Ef9IZy|)aXOD2%&+SB1)EnNbT7-bbWKaf2+*stXZa;wlQjc?n>ox#_s"
    b"_k8Vyp1~#a)k#3N9C%@K8+gVQrU$OqGP2=f1q+dKGuN^-l+qQ*+O4g0!Rc9(qET)Xc{DXvfqV<z#~#iR@z%j#ygB=kC5o!~&y6v!"
    b"+)ddra7_u8<#S4)r#|KnDu$s-utjcenb^#K>;dcV*_dfDUnoY`N-sw$UIG=ssrd8CTY1$#;lJt0uxG)oedkAL6^n*>H|f_-v}7Ca"
    b"{7wqrbXLCPyhrdb5CGz#Npb$-+2fTzo7lH2Ki$1C%(0D`yUj1Z_MR`%llv=E1Xr<1zXBNBHeaW=1IED%+yLr*b7q5R-y8MpZ~EuQ"
    b"7vIR*6A$Qp@SLjWOi{tvlHrK$#p-@xJ9t%-Td*FNMEBnG++xx!!fG2YwVYXI^7$6fzR%eWc8KZjvF5}J(l61i!|b1*T;MgCBs1(U"
    b"!70~8;=+%=7+)Bd-8Y7ddC!a^<Bh+ZuI5ifiN2s1NB9Pc9T}Hbr<bsY*%|xwS$akjO}@G4436!~!3BB@v|mQX$v65hfZLWn-M#ny"
    b"<KB6<*CrJUMe>7|-Dh{^MVS2Q<1e9)Y5+{5GoP;_N+z9vU(ukaNecDqo6g`Id&Q}bWO{kB%0dK!vEe|^FV2nLw;zA*UX40$PJ6-_"
    b"oc(jYkWNP!tPhhzOOibEVQ!q2qS<R_Mbr_&rjCH-9~&z33M`Py%yQYkh~r*!Yzq;auVVDAt|3y$?4m9LlhPQNltx7A%TWGA7oc`c"
    b"B)Y)M-__iQy-!0tGDHT6HpUvQ7^8Q?{l;Dcep&GAvU^rPXyLo21AU;>3;4r@sljXZ;bq?#j`nN7)<>%`-D|Jug}UXQ1+FtQf|VhB"
    b"kyf7ZZZx_a0#sU=2VDIr&hf$tjqadZF@A9F9Y12f>V)T3PBVKjD#Y{v%^a6de2K#a;3qA3b9VT(@ldORoCgBY*M0!c@3Ao6nBP0|"
    b"Kd&5gUKq~;{$}cNA4pLwG}P>lfQJ50OA+V?`TOZ@`^}*L_T8vrJbHM6+BWBy77eeiU%mPO<G+ov7m2`PoDysuYMVjB$;?l$&G9XU"
    b"4}m78x5eRRrf^KR6NfZ*PIjlPbweB3c(q&x^YqY=VX43>&1QI&KwY`)oWp*7qYX57G;bJQaySAU2S;ruz>aS>j?3VK9;=`x7$BIR"
    b"H(GnG7DWZ3cX%MmcaL`)LL`OW%=e~kw6s9BW;|)b^0BhGZK7wnwXSw{mT~pXF<#uGLx(eYYNPl7U!L2C$*Gp7T8e*UA6oPm`A|JU"
    b"6`;HeNwa2Lu)4tOovA;YwM{fxq9(1TXtIO~n?sE-((LQN8A=X#D#_5%ccN{gu~2%;iM=4!RGu~_s#+_C+yP=b7?uOvG*0c~22gK0"
    b"=Us#1SoBT}V1)nOptI^te{^zn{w<wRz%DBXZOKDF;T#<1uh`kusCT?YcNQ?21ycmLHnu$LKu$F30cfK4lhyTkV*?6pV%08(f?`vc"
    b"cmVzBs&m>u>3{s$IO~i){ygaSPR(?yusbdWo%6T7oFQhB@lcIc3|C+vbt4F1<K-h7ZErb5iA!}YiIk|k9{F176&B=0REEC&KmW&n"
    b"{ZEF`eRt6x_6KS$B^L%O6QJ`2o)hH^CW_Wrqmn-QvrYZ&fB#P!w)D=8)BfA@bW`kKxwfr?%}rsNN{WeOlumoy(bb?=PPHRh{H<Fe"
    b"Mp0iX)tX$bRM~Za4>N(Lhz)g}`GXU2BVGDlq8D&x_><*b+p433KOJVMzEWsXOdS)SJE%Fs+RHoOhUXY7FD-}a{U{tjqmqd9qE+M&"
    b"M_EWBk!1j^7uIgzjRgNkm^%QXu;myspJ25_jDa1xH?~?0^z{*wmD@u`6{DTR95Ku0<;6F>fpKwiBC%x|+}_SSmJ&Xpi$pP6dyPiZ"
    b"%7{K%H#X7s=_8Y5)m=fL6`pslx>x7=uEn!2L1ee<bWDRWuB5XNVbdB`8b4%@veZ=|M~330yL{5`zU#vzci(jeZ$JJF^$tXr%Y{Jq"
    b"G@=Ro?G`69l**@!EqN@r)({e?ji%7Rpb8z(zY88UMMUloKiK5!O<E0cP*?}e`re_ro?Ke#rZMKem%G~B89IzV{yggS&qrdN2ij3u"
    b"2y7FIp<<@ERdMX2d?uu)BNEh(KmL5y84PIoU=#CsSOmFfBI;@6!h7yDo#`yR@Z<l5DyoRhS;-VY7cICqj7&wK^Y{W)cH%p?^B`LK"
    b"ZnOoGX{9$H8?4rT5wdAekOFnChCN`b2E9v|@m`7!;hZj<73M<O8rKT3Jl*h+!qm%{y-RPw`OvV@-@iEur>Hl`In4i#EuIbD_dq`8"
    b"2y?Pk%KrUq--i!g!}|T(?0tKAF&G)6K__m~dqNj=T1tvx`&(L_c;nS=?v_a{Znuru9Wjb{ttK{gO^@dn6>lA_jdeWrnpt===ykpZ"
    b"*+Jo!$HR{m!k;h)d+9mQ0%tx*W_q~9)Ijf@kd3w4X1b$VCCb0d)q40f*?E)=0IZKO2HQF9rO#L9J?avdYEHdD8R#{21WdaZE;aF4"
    b"i0|ur_(^z?sf>!+lKJI;^a5Xz^&-Xbq6pbXMaxnuYqZhzgcf@fS>%E`MH~m@PzIQf`UZ|0k&=>AqregBO)<=@WVDwf8DZU=+1k*R"
    b"j1;pB7J3g5N*=Ed#d3)Mb3U7|xS<7Xi;q8d;oLONdl$xA_)qw1AnN3b?VD8q1hvx}qGg-$@qfcBHL=&5M-8LZq=)QIeOSzMrGRtn"
    b"eO)9`GhvQ}R~aLH3-zHwJb_j=a-KQj2+B9|X+po$tnD4PGU{D6>q}@67*UcdoSv@4rHBSdNGTjL2hjn}ZwYsv(Uv6Ypsw1P!x4@3"
    b"&_t~%>N8d#9jMijKT+b!T5w2p$kyaQX(t4h;PMjR!wbu&nQ`1>BS?OTitXbo;@bM>@B1TU(>5)JE&+%>Pps)aMOqYEjV>G$!OV%6"
    b"WtUowZ6~GKYKmz=+)(p!ShuYDx_J>%PF;s?Kyw#N%~liB81sB-lH9M8ER|rIoSN)Z6zp-{B_<vzAAj+Z8gOa8ii`OL$SR?KPZ?ox"
    b"fVg<Ubn3glH=98{pEI<~AN=LVU#i9^bbN6uf;T9;<iB`CaSi{xa%QBhuNI71aq1NVExdv8QN&Rb`e2PRnmI|+4k{`bsv7Uo$9O6{"
    b">UPcy;2@8T#zB)vQmY9Ra|z7*u1=*;YdjU$Yi_$<W__=^-)I^i-u(rj?HyKIH3PnuI1+KWn4{5qoYg_bW&Me_%^4JH=OiU;=(aBi"
    b"CQq{E9iS&JQYA5%^1`{rD9oG#D;L8e$`x*AcRS1mUJAYY_%Ea0x)UY4zUfn#g15)#JvAu!8mndPv$o!<C>4IRntvd#4k6&lnW-gU"
    b"CeO?C6_Pu#9d4C%wD3S~>f8-jZ)ocNMCUdk(i98t1C1M_&t*af!WyJzUf(t-(Xq_<KXCuY+g$<(<T~q}Uk$|#t;DX2E930q_~U;$"
    b"CFH7aja*h9r%I8fXMQBOy;Jx$4xU8wf|*d<biH1mSd#=dy%n*D$l)ZxP*_%LfA5eb5_qRySbaXF&z1*Ao>Em_VkK|3wgQ)fA86>#"
    b"*J{!786&I%vEMf52n(A$MvP~kM^4ldtY_H^YYExnI9P#<w8IyUJN4KOgi226tvkz_VPpV(DUe`Dz5Xf%C=WyuXaDw}{}<zL|M|Zf"
    b"bLYXoU4h6V4i-b6#lh+!^f59Wg_R?2F~tvOk(W$H3yyl#?*9z!{;%kp567_9?#G|qJ7<BHvKVhzKD{*V@v2+?JlPX><?2BTugKT+"
    b"O*^a5j>iFRX!Bi?l9*y<z24I4vw*bWRui2H^h<z5wc_)O%$YnVajeLydD4|EUnpX=ir6nv5if&)M?UYI8pnV8>%Vs3%Xh=IglmnQ"
    b"CA1qF>>lkeSnC;DQ{1L>Jn&?VW+N?bL1}V0`GmQl@}IPA5g?onx1J!lBjlYWq#UJ%`MEps>fUzLut2ksCWK5Kw}6)=hKFT^wTH~L"
    b"!bS)vW&$a_+vdcNC?7;}VnK=s<dyP}zK@+y8@IHDNX=1|yo7QfZOPE3plz>|D25SRiav8!WY^=qMc%Tw{?fU%V;Is{CvpBchwlDl"
    b"x@H_H7{b6ygOPh7Pz<0q7+egJ5C$2py}0_t*U7r0UPs#|Q_P*Qjoyk2Zr0@I+;ua}VE`D*q-t3^ovUL(%Foc+2^cBy^W^m7f9bvh"
    b"sc6^eosR||e@1=($Dh0JI+vRTw@*_E$sS=cp!dDOuzzvB_P$Lsk3mx|o+$Dvz#yMd6sIVlmX;V^u#Lvr9-7Hj=fNXp_gaQi{8=(z"
    b"zB_t(cJy+n_YO^e&Fdej?oT(y^^XJ|zWpc~`04w(nI24R1S>PXY5uk%5O}62x=W&QUyeg{%B(i??0Tnx6>qlKg@Wt|+p=PuW!i}0"
    b"L5Wz2Y1K%JKleo5PeY~MPSl@xPgH%U?g9dEIDNBfmJ_b>I2j7kSH|96-taZBm_-hbX+T+ujJCg5&9h*Xr6bSd5o|-BvIJQn7v~?c"
    b"rRACJJ)wE0uMFSdHwN|+9?%toE=sUu+H08%4i));<5<8k-d>?v<VOLhYTFor*tUOyX9V-7ggs%#5;$cMMsc)YVUV&YFL-GXPc9rl"
    b"uhv*npvp#@n1sQEI0UGP?R8bL*+adtci42z{B9|$h;>#7anBOEv-2XDpQ>A9+3lcJ-?Iw4nQttiUu36yNjKud3lL97y>p~&MX-}s"
    b"=iBrc_#Rr0#I{2Ba2<MbU*W|G^%kQ+yt^30y;8-<LsDLiSMQwJ(gw~h3g&Ady*a)3(-p|vbb%+cS}GU|Hy^lk#ZY-YQ%(_WjCFP&"
    b"m}?rw8~zJp_}%&F9ZX&SPglKyfo#zhnn^62aOneqT+<}lTL@F&%g$ib@13HNSQohW;jeEy!t`&LPjgMfl*_Qw9raIQ6vFAv%d{nM"
    b"imLRKAw=ixhUr<;dhhgP_g(K>iX*meyvecoNaA|Kk*(tJf89Sn9<FQW+#uru9d_E=HBlj9=m9JW{_b3j-T~7>Hj=4RI=1&n?^NV^"
    b"5+)?*;ia0&I#x_EB&{$7z#{0Yq!H`f0x5#+V@|3Fvqp&%#ni5`&6MlyeS}_errKkIPkT8@+>pzs>;jP?Big2{#6QrCBFfSn6X*1Q"
    b"8W~zZpA=2FK5FgV7zG4_RxS%vVULlsM`UOufdu75^~^<oY6)S6NE(DwZf&2Wx?L@nuv_7!LYh+)24^b@rIX)w(ordah9Xm4w!|Xz"
    b"9{gY>G6CkgaOE(IdBxh9SUl+dF2EP(5KoMiV0@7?{@fSnt(I*y2KrdA`_eXou#Blo5&W#lzb$)E$#%4o(?vN6pV&=h7<>uTru*^d"
    b";~p8hDQoK-gvAV%+xa)DDw=}|`=?BSkaB_y(!Sw-ry#UMu)c_$K^Ni2U)+zsOz`3jsL#?_g$ehU?EFd0&UX}Ck0JReSNavpQO@iz"
    b"J=PR&+WfFmzh$2#(fmh~Za+arbj>3+xiFa!AJOd<4o*#cg*qpE3F?;lQ!!xPD@-WXl*->Y>#>p9A8}xnbT+6=JE#yRHIFv{g8E!U"
    b"q{Qv-5r{W{Oe;b&PP+Z^7rN}7IB?9&Fu~&-oxVE582@NO<h^hn_0}zwQ%OWpIS(1beoyB|MecL$V$&r5v(G*|4V;OAspmvS9b)_5"
    b"a2^hn4H*eABgf-iFcYH}o`Wik6MhnTSn$JM&y;itd+|^|l&oiIL%J#PN88dQOd6$&A*I`?81GSV6yM{-*p%i4%I3@2v2@BYUTH?i"
    b"_YK&XRYb0x!~+1Q0zk@nD_7u9jiH$qtK?(Nc^c2>I5l;CG3g|oV9^VTZuXY`@8nPYn;g*#cYKbuw-iJ2kD+*lN&iRyj*JF+EV_|#"
    b"Kmfd@%*-TGE=6#rkfp0pd#cxJ2l?)z(qmTo#da^wE>C;NE<!DIM6Fig%ihV!i3sTnP=!k|y4X4^*g111Hk9zv{qxF?*7|Bnk)Kmy"
    b"hTadsiZ3-V{fD$ZK|kCu{P^FNnA8<0zzW1t>{0Wu)ygO!{~pfOxgqUx%oei*XXs&;F4(4k8_1^Z=((&fyI;VnIr9&OJM%E6nZHaB"
    b"nb3KZO2VY^Cxt~Lg{QwLWt0U_Er%v-7YU(Ym56wVHK224wOEAyeS#B7Pn3L?A(cXJ3f)9aDPX=x@CXl}Svp1%xg%>&X~Bsn2NRRU"
    b"q_JeK;P;*PBvZRr46k}y&A}7=$n@{5^MsbsYOb8_rc%8SO^dYovjqT^&wiT@0@l*DnEAJJ!0KSd$tjihu{fS76+9q0+Y=cgg`Al="
    b"AY#zlo&<??{LSY;Av(!PspPul=OR_-edl~+BsYhqd6Kiden+OA6>?<0v@#8GFXv>Uq|V!DI<mBr9Vw207`m&uZbQe$X1N<CBbBaI"
    b")aBD_a#*M3WETg(Fc&X25V4#Ghr|civyr#H2ie0+-vr|6npMTFAU>5$=}A(o6c8E#<8@XyY8neSU-P&Hy^l$B!kOg%BXmGBCeHa9"
    b";<@b1W~+M+D4`+8r!GozM}8vO#Pk3<hnWkbNW=k2B2tl#Xr1(#q4s+JNiCH+ZSv8GdM5VGQA`UGim~=f%HCO8qXA2iGeJ0G9y*tB"
    b"u9+-3Hy{5^>(i0c%_TaLB&L5y*(c?|w4I{sH()fA7oETfP4X^sqHv-Jo3HsMtWMpU<g{BLTjspO1fQWtNjd?e@5Lb+0aNL+nm+VM"
    b"FvRr17!_$^{A0iS2|dYfK5h{?>RZY-jHyDxdw=eu1CK%H&jgTU181e&(G0Hr@fX0HIae>de92+g)}huW^xBMKY1gs8JC2d#n#3`X"
    b"11N%zMlLrTVsQ#%`a1D3$V?TZUO5jy!Q^WZoutj0dI~?$jxDQbq#Pnh#<s|wQ-+u#Bqkuv0sn*6j%M|Th=ROhOLz|)wXaL&hyecM"
    b"@PdZ;ip!L5GW@&jUS5dtVy>F6wxzs)h(bw;Sh>zGGwK<9cx{d`%$*%4M{et88@V+^Vgn8keIwgUtbU>%X+Yu>&6J9ky(e%Es*~0I"
    b"A}TR(bW=lRCt7#IY=WF@JCW=A!h#gz-hYoX3w;hI{`|IWu9nlCgFMZYCL@p3T6%L41_=!^`G`v<$i~ka4b0YB7sexMvxw7H`zzrM"
    b"y4~jb!`l1J?2Zy%s7E@17Ls;SJw&<)g6hqT(n+hleye4rJI;j6W5LO?LD~s`swPUY29*n$>3Q!H2%7GU<j9$;$zW$3JmH>x_M&-!"
    b"sfm`}DwL{I+>2q6wX)d<E&}*47(e%*-L6$(+(xOha9}!itZJ<c3$s}Hk#YHa**E?{w++%Ebv-yxxZzc_G~f(2kYI@bR-9K3G5X^#"
    b"Xg!4Sq$-sC8%|EV;Wb=L7{|Udc_L(TuG14|`#g@6<}AsNW5zTTMa9*E$Y4A(9wNC$aNaCG{yU7@fKoHq7y9)BBZ7tl7*fBzok}ys"
    b"z)-xrlFYb(ZlFhoJ@*32{4Pf1Qg^))wo(zpYtxuBgDz+FzZ5Sfy?+W1155<6_9*Dy1%BictDe$_uZ-leL^nC(Aas@}$bYiySK^pB"
    b"(VOCvV(cgKt9|l^Oj$|m$OuWn<1kiD2_|#F)SxU5CExvxO^F={Od;S_Nt+hY0?hDlY~f5QOmOPagyA&?Zu6(G`#ht1=RL{e7g~c~"
    b"zp=FuUaVqNLJ>qUV!*G`M|b|Q&8ScJ0uqPflQ4t8QemB=N$f0_K$~dQC<q>=BS)~nWlBp9n2s-uN#OB4n;^tw0MR*1C>Gc9Yb6s`"
    b"2$PsCRycc=<Uv#3sEiP@E=Nq19ZPKyp^}&&`J4+ob{-ZC@K-W-h5I=vpz_{6<7QQxNCoj+1cn2~w1V!G)LmdXwV@N+HMO()U40*Y"
    b"0{Z-V&JRstlN?t1&|Hu~8>v-oj0I?XWt?@swNJjW-+VXf4U2S_v7B6@$X0lYIZ;Hn)-(Sem^kCWIP-(lddaY`3pf`5?KvY!s>pmA"
    b"=&UMQJR$B^NjkHMAM(8kZ3P0C!``K@e~_<Q#7EJ(8tOX84j=9S0cQTV%Fje=NH!+^EfAEAy7As+_fKNTI7f)i$XaI5=?ifq(>7n@"
    b"=&wy~(7Y*XK<+1KU|4SvaA5itp|=7d6gJLc1uQMLUT;yz*4@}IH{q2VWi`j8cx5YwVsgLso<EJn#XTg)t?{_8b2!`-1>|E^;w##C"
    b"FC7fMP1ogmvbQv@e~Mv@3v$0dVWYD3`$Ludb^An~*h0;JB7*Hks|7`|1?KSMzirqv3+EYU2(M37UkY~*V<wbM;jREujJ+5EUd%Kp"
    b"MFgNfwAJGnEw>!(sV51W;ZQL5TR;NJ5DHA?FThQ*>XRJDy`>TVN)wH#oP+D579~;}Q}(;>pKA5*pXx0WRkL#7ZR6ydx@FmbcsB2<"
    b"oS6Pd*(;LL2tLO~UK4AgDud%K$Vn?yT0-p$u7!3!8dwpd*N%Yc^xE8`w^x08)IaMD>|wWa+ADyXxdvC(qU+1kK&HV4pc*|?$W%PM"
    b"BAs#)cG2xMosr$s&T!brvr@R9;8k}2P48R2z)rfwB;aZyI#qU7lQ{Tq)wm3U+t9g(v!236qg01s2rB9-8<k_#wc4>{Q}Nvs235S6"
    b"%iC)Y`Hw`rgER8hL>1!PKz&&?g|8y*jKJ8Yz*s=Y?`vij8SM(LTU*CMI@{JGU&`JHS&H=q+goBsdrRE-1S>baTCsgr+?^tX!m|X?"
    b"N1l=s@4<IH^X9c_?5c;H8(F?8vWv=FdV=2_bPa4b2=DP+W*(4}^`gS{se&fBfxGmUk@>QuH%S7oNb7r3(cj>40cZKT9ti8KB*RGI"
    b"$OT>?-=GDfMtsDRTwuLdiKS39&QP)3x57*kCbNi{Lmq9AHa`V1k$$0ox{iSUCOq0en*Lt2aXrmLO&+g*tT=sbm^<<FXf>VsPa<CT"
    b"Ry1&$l>Ln#3D9SvfzNJ!+7V9}G(5m7y8+5BJIjy%ZHXxxB_kp6J2JPShr(D$>wGSAnp=4)0_+neiw=rj(5}F4@@B%AGkhb{Hhxso"
    b"|5Hv6F{P^351Xv@Y`~a2z9eTR<$&A(XnV8>085bt``cgtl{s}K+R=#vduR%WjyHF+Hw*YFPLY=7*89l*--dK?sZKK7*3vl2rB^~f"
    b"N&A}(fLS9=W>BuTTng>d+SN-YI1o7v7GZ$*{+ccniG?sNftE{Se~DQDoO@oezy17gl-U5bWm?snScw?T|3I!Q^|WhCasM!@ON16J"
    b"XkUt93V<>6BQ#2zz=}AF@Z<j-84sj*J~BAtOk~JgY2q9w{*+e;m|>oyoc)(W1~tZ>wv4ndB13=D4do<S`V|yQkWpkn2=9@2p?kOu"
    b"P0*pS&1svmt4zGkP+Xy$`3*GjQwi+vLOZ3#4xNtlV;->f0c5ke>)GU=`e~=Sq2LO0M``WY7S@hR`c|i_62mzur@alqQ#Ku{v$%KN"
    b"nL}H*cqqWTr1!rTX$!Y!OewZH%)fuypTeHaLEc||=B70=gvRirVSOqufZD_Vzo8{7t0hvBuu<#-l0*t|ax(;Bt5+cjm~R+sPvT6Z"
    b"fS8}%9D&I46X1h9%Dr2pa1ox8^7~dqA8EFJu@v8y$10-u_#<T164q#r4%_(S<m)-m^?WHa^g#P`0wLfEs)Q=y3Lsd;ENzwSGao!R"
    b"R?|zH-n<*!wHDslQu$Wi3C!Bg0(PxEh=NyS51w5!Nu@e79~YQ8e|a9d0qTihb@&`49f~;hyu1WM3iNh19|b1Ow5mDQy1%#cf#PV9"
    b"(-GTady~`j{Rn4i$hjfE^_IHRr6_3g<pA`9^op^+Zt{Kg5%;3)J^9fRh-03{F<Bmna@Lq4p`_=6BGgT=po4(B{bCJZjA=n%QgCGE"
    b"z^+P{B+n1t$6ZWU=)1r}?L=PaCzyT#Ax;(8Jg7Z25BIV~WUjy_Cdh6a)-nawBny=N3>|>sNmKaLSXG2*ich3G?}j`GEinfMi`pi*"
    b"+fy4;ImGF1iUMV+Cg1wYcdKzcd&Ejg%~Qqb0~)w!7D&(W(nc_sk?x1*MOAZsrkTyXO^0)t$<Tcw4xQ|A97RhD<Qx@;l`FpJ%*}R`"
    b"6ZNegM>?uE*1+2k;cYfvA0A50NTNzISP83CF~8e+=L}=eka|LjZG0=P*H)cD%2?8){FASCL5Oapctq85!hBKJ`Khpqa%GYMx~Tyb"
    b"+lN+5q{Gl6oHm<z(WjCjQ8%KFHerr%5Z6KsX?T;|prUMUl%XVA>Y)<ZzLebFGjx%Lj4_`We_-42xyG5?yg43hVf44Z{-3#L7aN0^"
    b"A^{w-P~OtLi*I(si)2?O!Q&iR(R5#6t|AX(^a2uK0xyXN*<&4VS-Eu1p{|W+n6Q%43_x;tvm7fOaX$^+K~EiSFcB_C>yEOF9Q4R!"
    b"4|po~u0;1#>-%^f+_OK)Y8iwmPjA;Z9mFVoMe|zdlh!U?Qu~vEaqrAmKwBpsh6kh5{zn{5TF;Zf1G%zhY#JmV$s<x-9@5mL3B3rB"
    b"C(s;uEq94Gpb^>@;MH4%$>1b1|GFFtF>rm%VSKNJ5glc>D~a$kn*(QwQPM#$8|S}Nbd0~KLTZa@7p^?9%nz~6m5h3%p%s>V48jkn"
    b"6WP{|pR&hR7prAS*m9Wx#$uPyLAcB{x{pI7t+lz&LZ<|=6lYJciyBeB!#h$S=hYE?D=l#qmTevqtc8Of-W=GDUCI(u6lZZwbCj9U"
    b"Ki>Husw1Fmzqz0C2!Mq^4x+6O2l`~sgGa|tbB)v$$@*=@!)B@jj+3Y?!01l)e8ro?;pS=i1a6^n57u*&YA+6b_2Xy4@=~ZYKSN+R"
    b"CAtsaXKcIoS(!b5J{x@eCGworXFnM~Vo}s%|Hu=UrwtZ8q><)#Om!}~Q<%ts@PhpdxlK*@;1+X~A*6MY;ciOOOtq4+KwL9R(x8zN"
    b"C38b<{*zzFnR@MU5X?lU=-e<Pj2#x+=bGiR@MVaL0D%X=8W`j@9OHZ0bneMzyZD;jv7j~KgT?BE!buf&!|38tNe8CE^ssGw9_!CN"
    b"_`OTsFoh7s0IyA6BJ-vqAIPD^PZloxSjW=Jic^nTx3eJPcL*$Jt??s0!C+c8;8!BdLjQel@D`I8YoV!0o%g<T+CTpIvoeNBE|^1h"
    b"{{>yiv@*cJgR>)LtP4yk>Zkf=oo>Z=2pylLCz)6I3!`(~)l7ldPdiVg6eBq*!zCk@KmN_TkIt>sNw%i2jQ@uzQ<HK1(jPqS@yHW&"
    b"H3*ICE#!imLU>d3Hb(Xgwl={o9+T*5QYgt95T%M2N+Ib_5y1kQivH36Z*$+a+%}Rd_}*WEnF$Zb79<h8NR(_kmZB($ZAz3$%9mDa"
    b"5FiPPuy`{;%948=aXw;WBlZvGyzj%l&!5bfY-Uy!Pyh-bY4_|ois-fkR28bSva<4?G`Z|IEpVF3qH$+FL(9pYCY+PWNnLieSwvkG"
    b"Lf;GXZh=C9kf_i2c*e6)j5ec?-+bpqrsG2}uf-^zrBeeKts<z_3!K0FP2R-9r{Ft91QkwRjGlCzaL?Hw1!vShH$1gJ{7$NcG-1AX"
    b"8fDJeW9T^)lVpUt7A%ze+Qt3)KChgWvsa(Ymr)l{+Y7iwniMNke^^pgwD&orP>fwdSW0rtT$+A#6IH*$ZAT=4)c*A!|5JpH4;+uj"
    b"FL*4%XUP*Qp~{9SMqQ6Y(~Z(5$?1wxG9^V~Lq!^kzzxz%k|0qb9u2hFP;v`HHKe!o-=nh<yu6rs%gcD2-&SeQ<c<1nCk|#w@)I#-"
    b"Cia8K%Qo`{EH_(PcXSPQr=QR}#UI47V?L2`p8%<1APVmv^A+$n?>L%^E0jKoxu9X9{Z{8xWu{XAme@zUkKi-p5uOa-jf`GlGh{Gt"
    b"bTMXGQ>II2irg;Q_K{ieeTxh!VwZ3aV{PCPPPI1q7=D7$O5~=<I!oyWs+WY%G~7S`v2-ZF3FGqs*B4Ho;JLzD?3-AclyWEjBx7!J"
    b"7@P{ue^i#HO}0NJ5op@fBq!By>NShqO5fpjnhbEoB(^)~>o<t|Dx@=7VR{jFpojw^c`9l9f#&ILX2NXX+kHI^&iE4#ueh0FN*xS5"
    b"9%w`yc}M|8*d}rxaU*H+cNY$et)S*4Q#u1bV}YR<D*B9BSJ$w!q3fE(1qhc6xR;ry<%h;K&1OoDP?0zZ6<hfuCdtt3)>&-*h8xi1"
    b"@RHLwfn-}}Xq<KC++ZVPjDdRIDAJNj!AEFi4iE7os=59iCa6++WL#fB&h$plc@lmE@ZcNCxA9X4oto8?joc8W8;$bF?9iMP>0!jr"
    b"CTU{C&yQRn3ZFKBiinav7Obd;PIjb<XUyjcy$&f-R7z~b{UwwpeM+BCMI&+%4e-Aubx5dFgunNhNme5%QC=r%RS6xhgtXWRxge-H"
    b"h_a|uoATTeg7Y(it0xpJM;{GuRZnEs<y}KBQRrXHzTgxV=w6X2<P@yf#P%Kl^rrUe6}DDkPzKpi<Xgwo`0twddx3vvwZGCJ2}p$c"
    b"P#C|E*M3%xk3YNsEerb*gQJk^-BSN!`u~o3aF>NW!7O<hxL=EfLmhY)mJm+=EvM;}e>FT=Ha9L#s;eDRHIB5;!-x3{3i)kju-J44"
    b"5wr{IUPv=CTpqtN558&I?=;(}gfC}x3dSMFh9vGg;d6Qhlf<$_hCovBP}>V0C=zv*<x9mPgDkrRo#goUuo52C%cYWdv*mJzwO~b8"
    b"R1+i$HmnF>#B)uICzs?)>EBcJXVXX-A|*$&a#A{0ffU)Bkm%^^ojFyL)2qy(4X7%>bhS{AlPt<p+zz@(%#($AqzrV+7#328pdTF2"
    b"m@iOh%1K!BumAOb#m%(|7=sB=Vc<Vx4tP#*NH{2m-?ZO@0m<bdgCEK&&dr8r2Clfu#N~x=Xjrtl12d-VziTFJxzsSEF@?d__Miia"
    b"W!^SvjKyPO?bf>Z*+#DtS|N&mTb)h&_Bfxv`|hLJTi1Q-W6ARvY1*zPl~VcM`B5AURsd#M<7TsEbgY2S2r4LwLOWRhJ<M$gWo)o<"
    b"39cM$>xgYYN}rMUaZBDq<?AP5G@H_G?k?U+uucdXOen2ltNeG{s7|ruo(zfv)LVyk39S>bEVfrt+029;i`Kl^4)AJ%ttzb|bbwT-"
    b"+CsSz%SN?H2ujqag(LL2FSav%oIT?&n7yyjvP^WrRp(#~6bQ-cZENl<FvQBD^2}k!g3z1D?lUhEL-+^<8!g6>pu*ackive|V}N7B"
    b"Km!VRNYdc4>%@t>I;%m3nq!P5vKRK`pZ{1c917pT$en+TouCdu)T~Hg^C!dtBQY)YgQKzn#f7S~X0>ynHLkk#_Gtri43dL%R7D^Z"
    b"nG{_=AL0K|KRX{id-My6SETVw)%Po`VYF(oNQKwZ4+vTh&U5lPqDOnYjv4dRSPGxvtnlc--l=&(Fj6a!qU13REwg;s!(;Glh}xUk"
    b"tZFb!YPfu!yVHBk)&gI7ZGy?I*euBZ01x55Fc~fvvvDA9!Ab$E+2`SR?|CB6klq4roRw4=%i>jAl)m9Q%}iI0d!QOuT^?YYvHjdQ"
    b"H*-YP)7cl&={K3{nBL~4I0apT-`-qXbv)2SfxNywcPNt%oi6+zjdLBPVDUXoFaH&9kF%wj!Uy8xf0v#*0W>~%*)>J?%B?=fcn$!;"
    b"T_qEJ$s8a=10$E+F|#j<si#u!uz*ouU9@xfFH+D#-+`;(`~;mb?1_uO*4y?3L9KV@D2D-sx=op*>YCgjVnTr=Tk1O^*InXu7{B^p"
    b"e>b}IxOtovY325PyzCxbo8Nv+Gl}DE%vOeSbk0_oGY;kBh28JZ76Xc6kz$O31is1-{Sm<2Br`Ts&e1%mG`Amq<4+U|BybsDomn)E"
    b"<N!rT;vy%rM<*i-K+HpecO)W`+Evw)&UTpYMDU^aOiC>2ORO2wyX>0Dva&ruXY@=@g<(ua)ksK{xfaHuJA+O5iXl&appE|df0lH`"
    b"(x~51>%5VW>W`XqNW)-KP-A6uPn45WZWkxwDXIqM{<_KGY_pQ=WUB`{HSN3eP!U)0;ZVGCGM>fg8US=1_0@8iOx4V4FSK+L4EGg="
    b"?g<JU@JBq&JCR?iG2<+HGaGAS|NDq=8VeRVssZyA8Y{w$$L!4m*PD;+XR8mgY;@A0hX4N+-~LxEudgb8#cyzQB_<Q%Cgmxk*c|kn"
    b"3WGm1i{rEeCc~c-`-K@OP?xg=M$*g3P31L)7dD?yC?XSGUg7tQY!5L)pNq?#@>Esent5pRBU_liKBZDEfJDN!XwtsKWz>=F1+Fbo"
    b"Te$!(zKg??EgyX-W*+K~gJIx}p(VpjWZMJ2{(3Z9&L|l~hLWjK&ml$WR`l!ZOJx8CIVg)k=-<7sv)Lq*$8frMdpbm_y22K(`2=qa"
    b"Hcln_fn-H}q85(dI-(A;<N?O2VzMHGoyPf970V^b)sXRr$?=Iu92q^M`_@c8JQ@H_Z-OF*p-og*!;JpK#;jjy)o!;ALaugN*P8$O"
    b"kN=JSM1~em5tHB{gKC=$6|f_!qV2OBpUgc8z5t)AUSGFcA0pF5bQMQ6ZSLx!H($FhT%q5g6Lbp(!O{t^){|DNOO8p3TRplJL%nf%"
    b"&bb0k1&(v2!8ft*^^Rti_6`fhhl{WKrK7!r+{IV^PTxTgsQ{Xe!Mxfo-11C8!we*BUO}nsnA0T+)cx^xb$I-Py5D_33&}tKbC#SP"
    b"+*%4PoUAYni2cSSeuFXx-2S`+4CEROok~oUBVUkMEml(t26V?6vz*K2H0dxhX0)6ONShp+ue9E8LX%T$C4xv3G}Ge%#2f<x&*Aa{"
    b"%T)nzb8*_wjt1#HQe4WB7)BGH$~|v)&1Bbg1!sm;9Px-^fQI%zctH|TnB*nWugZ%7Py|*hWi7G7e9hkSHg{*xzvi8>c(hi9JbRqK"
    b"+bENAXmM!#C5xyRy8Gd<*;D>Pm5pSmMZ-i0r%&4T>YM8p7F18)>FvCC1UPB<P-PcZGJx0Ph!?4PNu&)MQN%bVHSU9uvCb96|N16A"
    b"KXiwwq0wyB-qcV3P*4O_BXQ+Vq+_L=6=PYB4o6Vk>RidoeTx#~Y|z#ztem3jWa7?PRT2H}cDHbxkl-skOWz9z@gFr1F8ZGSCr;F#"
    b"pHy0cF(ry}5`V<jtfd$wq8RHOivkfD0FRkyj>YXKiWz;2L|>8X)9(_ZQEHi_xQx&g1@Qe_!?f~w3vGB9JVi}(sl>c*m6mF)lQfA}"
    b"WNH|k<YwIrvY9Y;$mWK9%CU*R+Efx*Dk$ku76z?ZJ57ygS+`aG<>l{5rWn7A^4Wxa+FrZ2flwE}Kmtmc7FL*C!Y62xDmy2XxeqmB"
    b"!6BuR7R8$=O(DRU2jUhdP9<J92$3MdzWgB-dOiWo#ZngQ>hmQ3C@S|*tnJnVg;K&dXZOTBq6Xw=8qm)K|A!}kPcE&a>wBMO!c7DB"
    b"z#6%*nTzM_meq5Hv>>*ZL3CBrIL5hQ?xeeAl^n5?F&_9QM5Ebo$O5RK|B|v=vvGMvuZnhi=c63GXGz6}(=<KLFq$2Ljkbs3meWCo"
    b"kAYR+I(jy?%=Bn>^-yQkMw8Zug&0LByFYP?i{YiFMas2GPaiqs@l4WGW0a1eP2A~hQ8Dw<0!M=dcicnb`J5@4lK2iUS@t-Q3HBvD"
    b"q9-Q%y@bEhxS?JL$49IihWts=2VO&z)4&3LeU{N*HyRC?7<4f-vuJ4f1B0r(isW&I_7yXg_ZNLBqn!3vE%!9!KiSmL#n`1>IW!cl"
    b"EPrs9G!|D1GKWTJoDFiMO7)k}McoI!Y@AI<j~m)72|KVl!eYr2Q^M38%mn((*)>8Xc0WWiYF0!>&FDbP?5IwJ>TAAu8e%^uKEK6j"
    b"EIJOlT*jO$gfPzsz%;aSxgN=Eu~^OFR%M`)VKNM%Sp*U<wIPZy+TUaW63<>7hQrvQ3gwp*2TOoL=Tl+K2&WK|!rXI?d0a)6IsjyO"
    b"o;u8EGH@BJuu5NlDV7(+1WIrc8FZJZ!={?l%mWE?T!f*bfY->e2VoRi3$D_?1zI8{@b=)kpe1NqLX9mv4QQ-|1T%Nau#aU&%0!6u"
    b"x<hw+40x6fl;d#RYucilGzXx69;M%rR_zSpi)Awotunlr&?*Pc6NVRfVZ0bEC+PB~zp}Lv@MM)giy(GW1hN15HU9N#-+moylMl7Y"
    b"V;em@@{Vd~*6owq|MTmsR%qbSayj>o_xEkAGW6gq_GfH#)+|PsXgMNBQwBds%=4`x5?>0>HzVQs45A&UkFGr|NLmXLLdk#&)%0Ds"
    b"fEBC7IEFDis>$**2Vo<9Z*M;>Z`cnaPIqA=9S7d!rrp%+J`NT^nKl{j1D2PPSuXv442zrrOL4>3CNl=;j~5uO<yB8Yfxa)r?o0xo"
    b"!P^|WT?lP2tBot|vVL_V?Pu5-Z6ch|{IMhtG_0=_^qdG2^-K7b8;;G;9Jrlt;ow3YYdjyatImvK(}Y`2=|-D`J+`Iqard>@CveQu"
    b"`dRg+*|ln|tFy+r1pGJ7GZ`hBt(AK#jma%10$8~oBT7yf@HP)QK+i)4DiC^p|7K8#af|_&%gJwg`t`wY(?UL{<@3egrukCoHyHtW"
    b"7h;y^6ya~`KES)cqo3i?&xL6J*u<EI12%NPr$H=`-#;s(s4(ur+b4LdU0+|a0eh?AkbotDBz)~585s9h;}~+PV@b2}`)F*q#Q0_O"
    b"SHw`}o^rXvTrPK1V7~+ZXPSkq%;535r(EHj$;Ut|%9e(dXP2$hdedrMH9s<*47)$w<{5_O<>O0+6&o12(FA9yd6U_L!!EYa;-heJ"
    b"0nhI3F-Y9^e=J-$STM77Iw;J|Kq2&qOz%U*c1S_T%fm)=doj>J2V^RH?qJ|d1ze=XN8y4RKN%oBN@+#_ISJ_^h^V7#grwRGq9$O1"
    b"Q8aQf@*RYMZb7@xfT7Sxg$RI+pGf?2pq)gv7P;(!GY(k#o2$m<b+dkn*1S_)f((V<)6g7z8lJ(~YN?HY7?CK4p}k`PF8q!Jrzz&@"
    b"g3nsG<@UW3iUJWV-txgEmloWt`|+#?=N)J$@Pf++ISrV6)h=O&kr;yfw6GV?c<DZ4PMhfGq^Sg{8d%|6pyi>>tH{ye!Q)`hinwQ{"
    b"F<T5WdQ}#s!);8_<|L_2p^tlCqFUc@llI0Aqv0$(%Sq@{ggz$qq0l;yacmR~n2YVW6z+DM=gHQqC+uMKqUQa0Z^}XEPc>Vqlz317"
    b"1>rBe$VrD5m30)9tg`;gWF4qF-8M!~d3%VFV0ipf)l)$a_}BjwzS=|w33*U2jh5jmFuJJsfQ7YNm%Erk)}J}?!U~Lu;S-vF;4%iz"
    b"0A6FeEs+WcK_3ahlWq5U{r+H()M@}|m3uPdmqL%3pzzbTg*(_08p_NM2Fd%%zKYw2_|)z;HTu*p9wUuX7-36fX0)%)VwUhprsS<u"
    b"@)6*MU?RYbw>HOi-AIC647|)&)S5>Kts1PcWtzDGVkxP^p9+Aoih~jk$GDj*$Y;WM1t%YX7%f6p5SCla0>O`3Xp_dnJqu<RVfWa~"
    b"Gz?EA)ujhGzMP@wD+7@LW&o)e5Z!#=!ewHfjfIcPRP=nj9k!aeB3)Zgh4_suFRSP;E8vj<&-j;-sME(`DZLd_4grIpk<2!Nht<;>"
    b"$UyFVPo+lc?csWu^8=;n=GjaW=3A!umUBt#VW)3!knq05)+;9wSF9IXW&etw!F2-U-6<AGysFmT$Ran$9km(8pfvI|&EF9L3lN*e"
    b"AWLC*^|MEP#onfEVEo7+2SIs9mNQ1*kEK0m-ZZqQf`KF)GwhwhU#9VtGY(2Gway9tk;^<4g2iI)60`+ihgYwF{QNyrc=hTq`*+ye"
    b"LnCugdi5%wgNG)6s7SSq@2CxQG)vehUkH2y`Wx0}>qmLXo^Kb3GL?^6I*yNc9BKaX>!MF=Wg#0dkd=zeNypoVW5}5_dcdy5e#Gn*"
    b"$cCJ|WaW#HH1Y;`{eaMk`XvyY8GD5`74;6LY%!JAj8I2;lTES71%n<8axb;!d+n*1yv?R!o3Uef6aCk!4Hs?le5fLCoBOZZ_kK$3"
    b"-H#&&N=EEn$Z%5rcT`lsYOHn*Wcky2=T>~~E~`cj+)599r5W8HE@l&=@`xRA%n%zd^V%TS-ot;k<5^30;!f`s%=T5ibzW~--B!2S"
    b"v`$;y4o<pIE)pV#UN#$7b$XjWC`LyyONWJ`_DXc9);rck=i^n)y7(2I;@eWROX+B@bQJFLF6e@eZ}O25ay+`nv9;hNpI|E5J~hs1"
    b"7hiQFzU0_hK|>P|PpZEel3sy$R+Ks1WC3<lB#n!@IDXIo1SViDor*8emUHnNg*Qq<JHvmklw@Uulq~U#UYW-w7>(P^(wd758-T{c"
    b"A!l@k!=xT-1c~@O4vH`hl8#<0&Rwke(Sc~Lt!a)Pjlhb=RB~~rgx5ux&tj5)&z+(aiPRVw;D!CggZERS)0n$JoIe?v)R@NEFtwWV"
    b"hY)H_zCkr+se_IwU`Gj09H9gQY)tx6c6i;EMRqs=A!tpT%;+y#7kEgdm>B3XnvDloR+?Bw;F~d<GB8*(CTKGji%ZXi7@N82G!;yL"
    b"f^((}+cldL5<!&xwm4l8Vd7@4;okGwOdb!CKrF{-IzYz|qQ`Jqjq)hQ@q{n`{ZO3;mTd*lK%O@9Bv6;}Cm3RQZ!8z?{k^kD2o(AK"
    b"n-L3f;NRdK8Q(a(2do|wACG9A4?P9;1|ODx=upHl^v4mj8Ls;9JrMo(!&0X4=Y-`fCfmcP0)erb5T$4cSmmSZd<h)^AGamcrx(nO"
    b";48ZRYf&HWt4gBM3x9xfsHl{3&@mCZsCt8bTnPs)nOO@S{iy<fMVljMVbw0GZL8h7ycJ5)pUcO=uRG<tKUJ9ZrYw`Es;DT*f_uwP"
    b"WmL!oTEqcT>h}3bM>kZkm(}uPKy%D=X`ysAw&$1uz?v_kt{;EVT7Ww)dTL?$LA0jX?$pzyURs-J26sPb*IldGs-9}1tf3)|^JV1r"
    b"N2I-=B-aa;VPIm<@zBB2G3E<3=G4S_a{8+!s=&lp<VPReKfMZh1YtI^2_3o&_ZqN0=b*UPJ1B}oWzN-NIcb{Dxm@+_(|*6-_}aJ}"
    b"-Mq1{PHXnt?&Z_Tp!sWgKIlBOC-*lGSHGNn=)AwEdJpdpE)QG9^Yg}R=j|`W>hxpdW34kjI6ujsG)@bTomyvFKka@fJQRk7!^e-0"
    b"JHuaZ>_K_IRw{Piey&ZbUw1~6QT^j=G&rm_y^o`O?WEex_0J2VlSzB^{`|f<?AM-`pAVi&=k9b_d(6Lko}JIj6T7=SI%}?uKD@~v"
    b"e9Ya9KF^#l`FF$pvq8IAJ$qZe8Qfoe$xrs*JKkz}n9JYi&S&QN?C5NEb@KVD^msHX&n~Lh?%8$o(`xwfV&~$^s^2shlXCI;bbK*8"
    b"zqlwqwrZa~T#R<yH>1mP{%z~9dAQ$pi(d-v+ndt$<!b8uI(RrZbow{<lWyr3_n@_?ofPfIo9XHF{mgvlH6DhSpUki3)zf+NYI^nX"
    b"xxYXD^>Q?ruTG!LT%psw?jJNwXIcDZ^mOz7qVRd=Yq8fpdfWRtX+2(-%){LK`|_lKcsVLwolGu=wVnRu!^dI4c2Aeh=gSWttNV{{"
    b"uYWarqoeMy@X0LY-xs`2(L8$7`&=DdJhl3@i_4Ft*7=8J*B#X#dNtF%sGl8_Ke@j+y;45+Tt98KYVJY9e%HS6`iIp|JKe`o!~Ie}"
    b"J3SlDcYYZb?#=eE%eP;>ozGqKqWx~%{IGmC&0U+_t9gG?7<?Gq^ga)q@nSmsbXu)DpHI);mA{;r2fzM$bn)xQX@0-@ZeZ`<3|DjK"
    b";r#3A>U{oq^>$FqUk-Zv%i(@!zuy_W9rOmx@=2llZru9<w~tJuHY9)O?^Wr`*=ghU0Ok|6cr4@{I@iOoea~IS*eko|(nEF!!d)F)"
    b"e$4P!Vd8vVaXm$ih!J@!)o>`^a&*UWZJ=r9@<q~qhUAPIQYK#9g4YujWQ7wQTGQoCbHCGVwd=Z(M$583#bYUy@oKfmQjcP=12lR&"
    b"y>2d-Lp|vsnU}8X?MCagnb3~(rBb_#gm!4IDpI>nx7zL+K*OC~Z!}v*p%>^;bHb>Um&WWP@Y$7>IZRQ)uI-$rvGzNg39E@1Ym*0%"
    b"_q;j=*1{GB5K3#!b7$^re4F4myN|w*V`p&h=tk0Z%C!ur30_(5bTwN+!>K(-z$S0`OT}InVo&?wHO9B|fVQ*Ny6S2>Y*!ONeV~98"
    b"O&d?*l#=q0HIY3Nppc*O2#4@)O7k(-Z-^O12UVM5(x$Q93ZSgfj9Badhqu@*#a75}bNN0<Pyia}$_(&Zn_PSo27(_=2gCqrwQidm"
    b")CLJ1ecJ}JN&ssCOIteQXRUhDslztfg8_0GTJGtfrye7)fAFKc^S<r3WOTC<vxG!J&e}2iNRaK0J<Ml~ND(-HpVW39^k1k{GCCSa"
    b"teYz$*v<N>)oE7W0olZ*B%rasnxdJd#k8(>8p1@Q#1LWGF~c|#Hsr9%L_REWUWPVBXEAMvju~XgiKBspBcGP`y|u#Q&Qw&}67M`N"
    b"i}>t|1fK)BjjPA)A-z3sHJR9p=M2b{!E}~SbSYlAF~yI3is-)6Ucc7N1G0+5)WxC33OdOM<S*Uoxpo6oMeBYbG;y&0i`M?28&LpB"
    b"utU}Fa6#oFBsq$wGTh!|oc9Si;yc?#XtbIjgWrEZNrcDRNMK%5)`Nc}6Z;CBh{NF!iBuZQg2txOf-SWxvUU_YfLlRTbu)SNJA<En"
    b"h3-A-bX5sqg6H0Yj6_-V<7|)5J^9PVsymWDzi2R=-`mz=Ikx)G{jp=&{r(EcQ1XcO06;iJ_gQA+BqY3Qb*%&^CD~fw&qh0|TR^Y6"
    b"HyvhRn=gQmnqn-QZloZMgj%a9Mq^T`BH;e!<FPfgU0B5!jqn>F7jydx4q=(`5oTU8yv5wU$N@fZf2X*JU>1QF{ANDzH&f?nPF}f;"
    b"7F{=+M2}*~$t>&A)_=xwLqj(bfI;qHILN}8ki?7-*<}!6CZtwZdwWxDHqIKbM@A|L<<tO3A3bNenp?e93jKSTbTvw7%;IDsV{_`9"
    b"=^6Yt1CI@lo;_BPOn!f6c>7nc%<SJW+a51&2u!$|)GB=j#H?aBWq6iske-1qIB+e_<{L~fT-Hl9k&;MQFlTX&NJzGx8olkYNs)3X"
    b"VNU#;2j%ED^XcEjwa8rV$U7{Q3W2l32(Zf=0S<?eBZ@dGyv{^00KV5}-Woyk5ctjP%h2Bdu(F}_kN&>lw;PMKjtt2ANLxexHfBs+"
    b"44nDMoqM->_o9Ok)$jI%-&V|6rgCX1=I}0L+>!?5+g^Cu$xY{@L=^bQ#0(MhL%A=U#Xfy#AICJPKXA;6+bXln%Yy^6U;(ur%obM9"
    b"o-*NE>9m=+|5Pc#xi=X7qcmz6^q}k8StFCjEiFV-hsI!E>_-p*2Mq6BLO(?-<&Lr0{j~WEa!<Ko<WUrzHW}m~j^g>e8ZCVUYIJd1"
    b"0Do{tWbFB_S?9L<T5ikbt%pgZ1zpzi=B&A*<ruYgy;JXMH&<`2TJNv64^(SRAL)M7*qSj}@WU?pT?$q+WX$7@2DAQZ!n>Vn`_xHu"
    b"y%}@ihX<=E#aN0lJSjdW{eVd)ao(Sp<%7KC4oGepcy!91H#~xIpxbf0D6QQoTa77E(pNs%=EGZ`q38(F1N0pueDBIL^3usyBUcK!"
    b"Vn@%?b?p+jF>-VnI`MbfVBw;yL%1}joE0KtJv=z=Tx;HJxFmmnpJeMs0)EK%_~RU;k9<Jzq32-sC7F}{z6-sSe&gnz3WGT69j@De"
    b"Qk=3B2J1U*g0F|$e0A$j{udIn?z?N;aIBZ+VpKR{l*<WRh>nSdT>3}mA>bFZ9dZEP^+#dx;d~fl1FVv85bFhabJyZIge~NlEdXEG"
    b"AuI*;a1gXxW+<a;G)rxaBWJCW8*vud?2}IIeVbH9TIaffRfQ-^<ZL)}`>s94ha3$OSbT>mLec57c52l+)|ED%eKE9l2mcNFJX41p"
    b"DZYq{OB)V(b@bQnXe0N2WZ=-6NRJyH(pNgY4E}TzbWrkSVQ9V^(JA)n{pl%I<MgoTCI<OTl|eD`bQRNTg{SpKsrHhp72W3U<Y-6K"
    b"dadbThC8$ray9E9FpreT!qKA_t+G_96jPU36#I;&f|Ix7Pl*dve2d3Zbq{le{O;I&pd>})MOEwU!!GR*UNS!+wkgXmGwu_Ye6FO!"
    b"$4qx}!Y7Na8jFhpVY7TyyLYB5bj@Ind9yhMK0s&3o(S*h<!CWm-H!z2*nO?}3R!6=GEnTlZ|{@j0*!>2;yZmXqM>D`Gwu3$Ihsv("
    b"J$HcFzIil!b}vK$fa1ED#lTp2hC7+4%MN5R@QP{RvfN>M;c;*1#lUx&4vp)5$#{#tfi`{v4n7c|q_H#X_3PIqraHt=;K<OOe+&nS"
    b"IA8Nle=V3<{{4LLeR*Fhw-}6>1AOZp8njrGVvYdq?hv3)rdB~Rozr-XM@ZIMJ}r#?g2`EU6C33$`i+;$2FwC~JIWd6L2}+b{1|I!"
    b"vW6Lwy7{vbJ&V==kS33L0&Z#2Aln%*nXG|;&BF@%i>%~!{v*yg*5WbjbpB${&|jc?j69XB@pI@;S?z(@%6uo_SVx6{I-D&pW}psL"
    b"na3NmB3!PbQh#)4im&l`{@V-yID5xb2uApwvS*?W!7p{4YP@OJ&#m|EMwbjW`95h_LVoem>G$yP^0Q8wT=)~Yh2Tg7B-T)wkXD!F"
    b"p221Cv|$!-7nZN^+(5JI$!c;Hhw6nCs6lS$TYWT`xRx`)Q0wR`cRF7!EmVF7@1uibvwUB_yVYs_;aDIKp9{fRj`0nG=ShuTy{a}_"
    b"=T@t2U0-~R-&ybtAnoiM_5yYe#%KGj-zmk6V6O+juk{`87J1UUJxs;`D9brLg$+s7F)wxG+bbbP4OYzpraaAFI8kEm8Ki+WbGaA0"
    b"{s#D=%BYWCv-#nqZ)nva={Ymxd2~0<#FfZstCT`Gvdn242|RcBT2S)eb)oMkuNAbl4_P!h%O)%*Ac3o!!bk=)he3hy2e9`W^2KX;"
    b"u^4Mi49bTPgXqBR;Z!mq&dP}KD+U%)%Ou%^LwU`lT^rkz-oQRqao>4>vW~pX!s$Dh0uT=&kHm`~i65O_rNY)J^IY)l_J>$lJs{=S"
    b"(YhbnjO#{*#2F4@NxG4;VUcb1KprQnwB>r1K!k1m4)Ss1%39zSe9?vhmqj$Df;Nch^agu4dGZkT>7xHC7VF8tcrz8Dq@7dZRcSU1"
    b"tR9>ZxVnKk8QD|vCmlQJRm?!C1X9FvW8f}$MMr4kOkoTA8!IeSW`XavH*7PQ;%voi09-|HC|*$@TKb;Lss%&$f#j#1QXZh~=MXwI"
    b"2~dc@i7$EJ_Lr(pN=nYP>kD=RnEB0CnfArlV$w}GT-lqiQD7i5rD(w%c#0^#UJ*GQPz#T_oG9@(g5wKk?jW<lJ<jI+3FDm>KcMDS"
    b"qb5sv0pb>lWXFM)L#PpPr2sFG`#-OoX+H)kwSDRjRUL<jQtH<fObpB4K_iFKK7}={{<1HsXh&zjXX2{1uMNp7ooR$na22p%`<b{`"
    b"kv$bz+_-4&S(H#wc@ZSv?(8U~-)vjoyM-K_CC>#0cWF-@^sGZ1Z=Zssu5Uk@jiU+As|A3{MXxO8rlv?umAVwg9ep$PR&z?yJD_QD"
    b"aN@rhGRP!P0xR2|RItk-B(6t(dj$LG%)*0fv4gv{cOY}}>y@_$-Vp*X$Rvg+D<-BQZ81D&JbNs`*`~P~7>G~#7dd?W$@J|hj)3Q2"
    b"w&2=F&1Qs7H&Os7>z>G;2m>}TXPrkj3i3e;hpK&VBzjC8&_HRH`C5hZS#ck9MH;JHog(wZ98thJX;s^&)^)pe)@asQmUAg9s?_l8"
    b"y=bKv7K6kANTf4hZs#>!4CdgD08O!|H0Qb)Pv}4_7A3_d5zrI^3Big(6~x&TWLSjKw40GM?V<(MTAe!!xMW#USy?N<@`B;ymnf~l"
    b"*+by%`&orqYHzIeN_s+^FAJpilU4DF8p)_3;m^o<vWD&xR%{JrD|9Ba#WRm&A_jS94J!CuNr0%_24X!`62JtJL6Ba~K*bRINEWW0"
    b"u+)c%4Jy=Qe?MIB3~qXS$EKAj8rbsn>oWcO*L<mD<g(cvHta18a7_Q-Dc;>4A4kh|&_qSzXZ={;VWaN>NHW=-jQ%2*f6`xMcD>ak"
    b"!(L_a8?sLnm2S%DzfF0*1{O!R0}qaK95QETm<@1`vUocgohlkgqz7oIJH+B-#LkHVP!wtQz6EEbaZ&$J$m<5j^#IZ7iQRK6x;vg1"
    b"@=jtRbUM-e{;0IyS?%hjbyDrr4a(7IJpw(ME$9VW#jJPrTDR3s8f;-tEUXnT2I@3^ts8;cAv<jqz4P&^dr|K;lJmUxR_>TxBJL6g"
    b">$Gm#wYpVnU0yc2#&R|r_eZunt^BTY?1T*xImPvFNu#p5Rvy(Mt@!P=D_}BgDV-ZDznnA(!yk)fajpQ`kKnvw%o=+l&=&Dz;NDY?"
    b"^O)NgdAEtZHCPWRh7Yz54<6eAJeL6o<x{8{r4l-^l9nCuYhX~okx0jj-@&7SAIpRWi&1Ibzfxgei6pGHMfjq-d<KkJ$X=89v*rD="
    b"#k~4^^FE0Txm;OJ#KyGDiJ23bPMHNG;uR`sO#|vKj~#PPX5PKA(i=*eE}Eqgc8dGNMQd=PH6S^zJ>3^<9YJ3NjfBxuV+WL-_avm@"
    b"1RW{ugY(R+vq)`kGyWxM5ann9<;WWBDG(2MO4LJ7G+JbInSNj)VCXGV4!i`=X*-uPgrFLJTN*_s0WcA+w@jN#l+Zx0`iE}2T0>`P"
    b"95Qrt;cZU;`JkAU%G8jV8`dN64NLS^e2`UC#_#YUv=YuA{)k4mFyI{<EA)QTQ-VJ;01e106$-oyy-~5g>(7;eY3m}jBjngV<ZAdg"
    b"rL!Sj7yKzzw~;mEK~6lxYw<nqiREef4nkK3c{WZ5gJk8&)GrC}i1R(0YP`^rL86_HF$AfnALoj?f&Y|r!_1NwF=iq!-l;JR-|t{^"
    b"`Q|p_W8ynDF8*4?u_Gv>*dm-`1^zo$(q?!O*(!u)$d^PwSOAvQtyoR4zywempdIzrnSr^g-7)?}DGtd7k68)%`6b0*9O}{17N6X{"
    b"iYa7F5a!S_VfkGwIta}9Ibg_Tz5QEGC$H0<UcWBZ>Sl>OD8K_g6g`MT9*v+q>Q?KR2PuvE2JwA+$n7G~^j!SM#7w(-7Pj%Xr{Pfl"
    b"na3?Ei4%_L7$R7oSz~SfcL5&Ug)p(w(|>8yV0t^OMN!QWm&2I3wC@d3q=54D5(JM4)he<67cc<!kc)9-cSH${5T2?#myNuV6^T#v"
    b"LN{=i`-{GLK<6g=Hx^VQ$85PM?(@PJbmPzs7d@kuIL-txzz$)igrfbSbtdf9&xsLrz%)+b{fjnZYzdRjNx0)kC)ey?*Kw!~VpvT0"
    b"Bf21WL2=1qE(QACapIdD`3+rfckmVZQ$1a&$Oz0PC@~W7S#((w4@)_I`%3%hTDB}&Z6u8?0i4#l&39Nr!q7Mn_ZgrxE;+J5wI`Sj"
    b"+a1jtBSeh^^oSr3U>L82!uSP6!nObrd%Bq~6iWw(<s)4nBywm+xdSIMX_)Y?d9dF&x!moXHf!2^)f>AWrq(3N=(A0#IYg$&3Sl_R"
    b"yC;U-k%Ay0JkP!)<UyY1?r)N#fa;Ep;Xk7zbP7;O#p!ue^&YHP(2;;{`<AudGnFi0g<@h$iY&K>5pzr(Fho{%vDJZ&T(?x(!{ApZ"
    b"P)B~tn)y2g%>fE!8dBw-9R|Jf@!fY^paC4QWD!Cr1~K^hv~RPj323YaPCKx?&8Vi&SAZVkf8aT;1W^QpUlz0JJ+rW*QPbio(M5j)"
    b"P)f{1a8rtFGoQx`FgyeYvl60FDo*VJQoa>F5~>)wIQ6SQF&qP|J4H()Ko;}7P{5pkpN6$jSvnX3N`R7yFpI!;u$lvX!NPgV@#9vg"
    b"=`JwiGHNG)ED@Vv1!wHmEFPQXJ3}A4%jMXSfIOdh6|=k(bXS2N8r>0Bku#A8poj2mCx3kRT~PK{i7Y}4zQNmxv$T1(Y8gR8KnhvL"
    b"soD#Z<^|0|LBtC?Az}(dPs?c;baliy3@>YF=03p2S=eK(1k6z`SAu6{|Cz02Y~-Y5k3mW2z(2_+Fm-!?8de`pkc&ltG7;9z%#}++"
    b"8(6(~yqB+uP;q-D{GW|HB5%gDb?W=p>(A!w=D+xO-RfS{JB^No&Ox;n2HAG&R{P{k_PpuP<TW;VJ`s?pDaOPH1CS01T<O~$YFU#Z"
    b"p13Vz7bISJKU9db2|Ou5nvnz1;mMk<mh;uJf^LO6`(2~&goOyv-(MUzn4+2)NS;H<ub^*qT{KjvI0RO6p^No?He;a?lhrbo4)QPB"
    b"nfv5mitiy@M<BTKdzqCCLd`4iFXLx)iKV;^aFw~s-QM#q{1YG=CH~@CU#39LmkPicN0F*fGIg2%y~i?<)cNOpjD^Ixiz-BXIjl#9"
    b"{R41CjdDJhtyI{Pz&d3QB({LP%)W%Dx6ot9+<+NK{y1AD-D&;=462K!WDIJ&E;<W|qP0>vFftQ>xHonXl$zKZkp5D3PQAfst-`!K"
    b"9;~+?;{LyHUxI>(b3hCC=}-EO*dw5@OORjn$R47Gc{Z#J-Kh^Pn%K%0lL%5~JShuxL_vXwh0nTIDu+BD9=&FX<;cs4k`%^pg`-j&"
    b"msESJnx=nT@xb!A8v4~t^HyXkXQyBcH)OaR6$3rr4YA9(zicx!LI}s>UK1LZ0T!Wc4)34r{WtG_W|@|OD1=XK8<Tc34^`$EA1-H%"
    b"!iBAkX5Mla$j3b$aFJ%v!;A_Twile=Kh`7JuQim*=MD>p1_gVU5A%oRc!3??5jnZiP@<AJFVz|{OU!XNmh(A1zg9d?M5^sif_L*h"
    b"&z9}GQaoZ&G!W5hZ}VFFv~j8%q5X^QD?YQv_LTW*d{3T`oQYYKvg&n5nwgt4J7UdJ+t@~4-A2mWfa^ooU6J=8BICbR$oR3`4`Ph@"
    b"=-C5CYRt!o8aKFGi#weHjt8(06l(}!&-ZK;qjCG~@)^@Lx)Z)t;Vp@7n8a`U-g+B(YNJSo`aP1#7!-2``?tvd?X!PP{@m<uAaCK2"
    b"75v{Z-yr-Q@WIg4zK&{_48FDH98Vu6datBlx#ZqKav#D)v_9xKB2{tOxVQLtV)u1OBBm?j1R{eUfL!ae13m1A#<f8R!ee>t@fS?R"
    b"jDdR^3*6)Qpx*H)ULd<qF0mWt`&lO@3D1a1Zx6@cqs94npRAb^{ZvE@tp}9GBc)Tc=51o1IMN_(5lVx^)<^iZpVT@XLqy+14B<K#"
    b"iR%l)h`(o=pm2@Y8M^1Hw@NiBYM!_=jE~@7OH&&~&{`UG;CTIo+j9`XRfx^xd#={o6;7Cd)S3?%b}<HOD5<z=9A!B^b8R%6FE193"
    b"`E>+Fv*MvzMY9+8^!r|QaZlm@*Q_2Zn>T&1QoX*m-qqWkM(Zjo_1*&#W!b!2M&I2<4}e{A88CQt%!-b6)j@1ttgtTN$QjQoIxq<2"
    b"kg(jvjJB+TIiIPXIzFj#o_8ll59uGEJ$%MoG5rUP?(uw4d*hzqxJ$g;*`-gPB$r|TMmfJ}q)%b8cytQ+-TneK4A?(?Ce)7YDxc2f"
    b"(VNILRz${T1ZsH5zM!=+>#sAt2iT;~h*H0Cn4tRN(Oy(^bm8(R!RpfsZ*@ligMFRxV~AEXkoHTbb){wc3x^z@rp^~qb!OA&Ky@E?"
    b"?^kX*G`tbc<HO^yhk&L7ux7(o(_I9#na{%@%jdaMxwe-hX`v^LD~vk&CB^qe^T9xzC*@6^GZw?=_RPIJRlwyyVZsU`hRu0NK2O*s"
    b"tjNfx%Vc(#u%I&TkXj%MZ1H)gME9_Am&AYb#>ie~q9YhQK_?Y!s+_&Yb^tz$5=vT~TD4gZ8=9Gegk0>>0y>HR#e#`4tqw)`7~v|v"
    b"h7@I#RfZW6beNk3&ZpjPx7x=#>3t)Up_ro1Ge|3w`jfkqMFTd-CvP_08>}XCkZNh>Oj|KsR$%E4T-ty}<j2KRS4l!gbZkmXrEnw3"
    b"r?`<sbMdn5Qu*+P(%G=!kVT7?((b`?>(M;2__@v?j%F-ozOqmQ?ajuIsEdXMD5<f3!eSUtz%TC+hTalwtZ0n#i4Sf40j{B97%^Op"
    b"k^k<kPzi##oryNQ)dSLKv1{%QYqj(Fs9wiLU|wOq8v+eL-qJt-t#<&dcKy0p{b*5z)lN3~l>9}jKlR5zBp>0DAhLAKvnZlTfkiRc"
    b"Kt$oez_stEASJu~z0eS(AIBQaneb*Bn*M}1J7w-b6@9fF?v{1Jcv#1AjG*|anqkW{u-O`PjST`_I47k4rYN_~Ph{GuLm!;FRsV3^"
    b"YIph3({yde5Aoaf1o8oKXV{?i(_`(0_Y%1XEOSzMF?gv(_q_7L)3p~`CbGULgc0M&i^WLApS7ntt+VpTvU}7DZt4_D%pKgUsWT(X"
    b"f#{1?7vSc%J#K=y*0|Ni#h6)6SUbzv{Dh(cZkRM<h#gNQw3qF7b(j&V)8AE_jngXbk#20d<%RV`*GJ+XAh{kX_Wb=})Hd;2_PcR3"
    b"BUizrQhBpZ^FGhdj(#Y`qk{uoi3S1Xls#+s1^I(yb?yDNG2k}DX=Jc1WSgREL8gRr(w6YUjp!^e0@|R&$qw_4p?)f4qc*JYeT-6c"
    b">diBBMY5Pb1x(Byk26oVX5eFiAA6EMk!4E>x}H@VO?@3?HXW8j$ev>f`V%1Kqnk#A8zb)20`4^Im`IN^5!DPA;$XNv7Gy%|Wt>d-"
    b"g#863EYiZR=4j(tu($x<3z~<U^ze2PLM7KK3eMzZWJsD3mxQPQwFX@B817FNWDvg8aEgAILPh&sCj&chFvmK6ME{o9+IoOBK^MK}"
    b"PW4zTR@KIu&%U6mLelG?qD{0-06_A3rNACyx?)p+t;GT2Q}FqrP>F^3=&2Rs<iXY!EQ@}*SX%$#b+x?2n5eqJNCOK~O{qYN1;q9y"
    b"z|F|M)qZb=T^2S{^tD)-Y8DZtcyAB!o91E8pg%#XUoK|PlG4I&gG~ql!!J>3FrLlknHVWR8KiUBdQ)e#AnFPClVXIQeu6V;Sx8wd"
    b"i^{}X7QVJDogG7_qWJ0m0Z>Z=1QY-O00;m803iT5FzN{T1pol_5C8xk0001XVQgt+VRUJ4ZZCE*GBPh?Z*ysFUtxAJE^2dcZtYjw"
    b"ZX-nyec!Jb`FYps`-KN2SOiGGE+P^VLTFTdOGb=6W@emdfqmr%_zJ#*KjBL_9VfPv7?PEE013+;dAd(mS5;S?s{ZL&(=19iuC8dz"
    b"i}#wv>$9_$&C8yqsf!I?3h{!rY4N<mwwq}lGp#BtJH`t0I^}G<RwP|9S_Bpna~R<|Q{arzZsj@;!!*TqLvy@n15MXkC9O0S?IYtd"
    b"s+4WyB4(akE|O%*CJ-mb<xa+B9=o3AVXRB_l1Z@}zo0Qy<=Z%{HZ*qAum<8MOkr}GY2HqC#U`&)w?4mKg9+HN11??-&F10_tfjuW"
    b"Hl8nCL-B`gH+6G2tQ)!{Y#jQ$z|yzZdrsYI3thV7tu_}hi|yYr(#M3?Z*N{P@WI!-{pyns&l+Lmiwy>zALh7T8vFgHKQ`Jgwg2?T"
    b"#m&@rx0prTY}@!I_PN?4+3vHSy&AhYPwf<G9fviXHRtLnVfTo>Tjw@xOUYxqLt~y>#iSN{(7Z}hdo_%BZh-4)U60C&!$$QSN|#fc"
    b"yYq_~UhjtyM><w%^SI4>VCv4hnfi9_R@Lzb$JA{uH|<5;p&L@WsY{L2S}QM}KLBm}Deo}K)Q?!Qd!WlZlDM(f8ReaG4{--!nmMJU"
    b"m*#=E>ZqOhWu#TLUl?^?6ae+W0U1{9#k7;j?#LRp^JY8Wvr}^Cp`JO3J7^~)Q{Jjm@=jPQtkwL4$U6pe&!w~6n^Qs`+N{M1fhpfn"
    b"(pY1ag4H*`xBJ7NhV2-0yXugb(*+4_YOb;DNEViiF9JVKAy|sRdtWf-bTB+8mqa$nW=)KHO<8Lxm@z7buuqspxq>cpjxz%Bavl(8"
    b"*ZRmqAmfk{%@q6Z@A}^|dB}<NfY_`tTEjl}L%a{>_5hwoibvKQg>z2ld0NKlvKpzRu!W>|!K<iE@o>4O;G8TT<_7R2$W3^ajk1co"
    b"Et&gBTqZJ3Cw9yVmtD$33kK?k^{xD%q)WznMnZ^~yooki<w_RBnX<$pCvAieN<mXwTv9QW<YX*TM@Nf$p*&_VLSDnP8U(kyFbn?X"
    b"I2VpZ#zHqO$rq~~FIkylIsOPQgeuY&99u}f7_N#bOequZ>{7jZdYdd2&pK44qheX7<P_XsTndm%WRne+la)F%9d(3Ph0-z0LLdw0"
    b"ZfWxEv!nRiaWQ`?7poIoY~}x4{NLtc?litnA!KU}^!p3s5!(rGgcMIAWTd>iqvvTt2CZ=^PHugQklo{iY>f8e>4XgCkx9A`Bn6$&"
    b"h(Ylbe3BU@N;-`+*PLW@9#rU~Aa9gIV#-jQB#|E_Wc5!IGLz<A2|1wdQHji3W|ZJynNZL^5>l4D6dn%~3mKlQh};!!$Q5mZ$0CL1"
    b"_Ax@vnt>iE@l4T}Y=b}|M-VVr9$hj1Ya5kyF4t;iC?{S@5h#IH#u(GTijb2LQF?UVnFRNVn<xz{g@WhcY8IIURT~FCMFssGH(W@r"
    b"WN=zCME+?)UJoy(H|zK`M!p?5Qn)@|y>8CFdG&HP@Xs(Z*MHB*>=7=08WR^ng1&3eqOkiAMM8fB(ormk6mT(eI!bA^VL~T?@Ts+v"
    b"Taz#&P&=#$sE<tL@L13)ZkZ(_MmWh7eGVojLN=sSNLch}s;0S-23=WUA%_@>2#7ck3@&|73tCTTXqYvm5?T}#Z0V%HPlga;LgbLN"
    b"<P&A*$$Di{l7feTu7xz3MgGK~MT1yb1f5ijSS2ILtavJ*?BEKc=q)JCz;lTsx|zYg#S>*^vqHylFKGAoyuP~xW#;wvaLq$tREnz?"
    b"%j*!i4dC6yxm+!;FU`%*xJ!Q2AlB;L`uE@Pj_^LP<-P9XA^MBD=^p-dJ;0`0H^XLLHqHAd7X0zcuLt}Ya_t6NKd11oKReO}j60k+"
    b"HA9=vzx?<F`l~#ne!SBL$S_d(@4xMQdy}Y(E9(1p$^fQa;a{Q#3UyQ2ZZFo=!Fvo}YN@<;%ILpBUFYPH=-pLJG899pjPvNMKvJfj"
    b">$A7d{sd4<0|XQR000O8bb5AOr-HG4ln(#^%`N}{9RL6TbY*jNb1!dmb7L_wGB0Lfb97&GWpi_BZ*DGddA%BIZ`(%lyMD!%hs%+U"
    b"qDZpys1XI{Dst?rT?>|*_RbL&6uFYw@C80B>C*i7o0(mb%ZHK{2UJL8aUV0Y^PX86hH)8YBC(y!dlc+uv6!;8mjqio5p3&a56ouk"
    b"JcQXOw0#ytuJBp3X4!*au}Hl50rvXoz%Yzn&kN!x$(WPvW0CgONfgMvQRJsgP5MdB9ou;j#p>VED3ogh8_*TYoIno7Fz9=$Vtfvd"
    b"#m*!T<Goy!d4VXF09kA9L^&R-&r)BAxF=Wna6}%6FfW!~!N4>Mvjhl~OH#*9G9GwI3GQOSf4O{jchP5;KmBVqy}P{miQm5eq0i=*"
    b"zs|1se9`MouWqJ4@{9kl2^+uS!{HGB_s-`F7<f7CP3J%J#nt6>29G0{_;L1cesOd4j-TJ2UC(GyZ+<)ba5?*>Kvg_m%r4(w+~JCo"
    b"VV|9xyzcdS|14Q(2KFxX{wpRUtLKV!DL77IGOg1dgU?EY&I5oz)|s5IJzsEc4HA(?{-ZFhK@3~MEWIBu*>h%)w4R3|iqh2KiI+N$"
    b"oIniX{nj9eiOBLKl>8sSH%B3vX_lC@(6WF^q{mBn>IJ!PqxSHEIulnb+5&syIY3*J@_Xa_m(h647nj%k`t1GX)L7Db(n#Dth++|%"
    b"MzS(2W~b$T300%9n1JKjuIa-bLTOoSGLhJUR>!x~l%1=k*T7mYRG{z}oO_{{ac-u<U-wIpeRkAmPMmWO;E2gjQ7EhmKWS4QdQJpX"
    b"C{_A-%Fk}67yR~eG5yfT$BUbrANlm=-He{D;fI_&9@D`5_U4YCU0qcVvtMV^>gjfN_70vL{69;QDCtB$kV15#FwHbl2oZpI&*#%#"
    b"xe?DekY?T%OMMj@UBba)d;x2#jfL>u|9r{sF0W^|d@(({nkf<D$6Hs711(|5yNY%Asiy0Y{m6DXY9=CpMaI&s<e?EXX;RpreU+yG"
    b"xx|9c^#w8LzSzK;CZ}qv001s=%(iHCVK$KG4i_jb+FF+z&9Cj;&tMYSQlIfagh@``80jC@XA==bnc%4%#J+H0{v2Gh=v<QsU)U)v"
    b"x=ZrLnjr8Z4)*1G;iiOAsTNqv17E@JPN|<?oh>f-4`&Nq;E5e{?YIT5o?Uk>Mz_`p9@j4}|D&&$=duG>Z_3y+aCpAjXM!D-z^nn9"
    b"1YhOrwMfiD2XLF!66qii0T1k$$KcWm()%T-hG{C4w(EjRO{2A0&|@8jY*tL{GxSO&K{Rn_=Qi;&QQO<t*S#%HK;%yLEu?k7!hWwg"
    b"oi5O*CU}_PZVUkr0@QH#J^iI699?dol(-ln`sI*SDb(NCB8!|)%t^8#6QRBGMM??A<x1?Brt*xU9((j`$VwhTKf#2ii`#()=?><z"
    b"#12ykI-uR){sen~01-wqcY!g2Dj{W&!dHPvGe`hBHScUb=Qro)i`ku~dq4y(rcF;PY1nbhfx{a}R!Xx0Vx#ps72ty*cG}@an6$5t"
    b"K>BQK)jc5i$hv&)<?d4j<S9E@Vh~#yA9t^gKknS&$K4SAzjBN^Ap9uhM3-J!?^8ujYjr8%hba2QVXs*aRZ^H9@vsm1#l{OK3IiRc"
    b"c<9g>@Tp3RH80!mvhx`*nty<V>*m&2TD_M024DCaC^b*_A?QlxIouX$GeqG!aQ`6(PG@;~KU%WiCoF;F&^3$14xB`h%E8YvmwOJm"
    b"+R@QyY_T_Q*tqhv*<)O&2SSHjAx`g&yAShM!{OLi;t9PJQqNT1aZkoELW#lO;TTnQ9;Ml{vv*UrxOqQjl0ecDRQ<CLBUYY_rBR+Z"
    b"nv#|fkJkjTSLG^FDk@b04fN3ZO5sTN#WhuvOAg7U(3_{U)6(!zK2^sewTWB{D1IGHS6rzDo-En7^dC4jbcgKCq%fQ}a_FS3;JUS_"
    b"5a)n8F&peNjIyry*alJ(+6tsKQV%WHVro6`wl-)~f_OinT{en>)?VSm5zCV_j`{7Q9E$h&QK_;97(}aldg&wzu~r5qc8-X%dOXKO"
    b"^Bl7mV~J@wEUA-LOK)JdHmOum1UZ;%6l=DuQK{>CrLc#U@X_{j@&D>#$r_3A5N{N=zm!EKH*ELO4jsYQka-kLq2JocSGl_p2$v>m"
    b"-tIXw&&dHEPMo(7P&#(xp>Gu2Mh1@+IG_r=&@3z9enG;sHk`V+TQVqlgJDE60D`Aki!7y6QVtAK8gP?D$%MY^ICSxpIeC{%@Dn?Q"
    b"+dqh{wI{K?R2&q)xi)|?;L<+F&gt;=?h89*p8@w5sA;KwYf8Uxa#B0Il>9-vcKQpct;i{fu7=ubT~nK<6DgT)OLKfk3Hc@$X=W<X"
    b"6@~f-&lS-;5s#kO9<0&>S;e=^UJj#P%3qBXB?{NxhJO<Kf_+iys>gOUme?5Ri<L#WO6y9p5^yo9;K1;^32h%-wjU*Z25Gqi!Bw~u"
    b"^gbG;#C<fCv`j=Lu>&<z8`DeI00f3TFI0Lz4?+z2{xLu)6Csd1q(P(8(TgSOQ%M5^7!bZWB#Xg+m3{<v`iXBnH^VNHX(A5x_AMK|"
    b"wAd3idSQVd93d>4cmf*o8l5A-8`gn52ygR{)u4=rO(+$%4iK<6%ONP6@|%wJV7t+l(>`!(_j_<+qnD@h4?wK|E-lKh_EiF|QKi*f"
    b"Qr>1=THUPe6ZmSY>Z3}AL*XGcn1dE+;jGdrIsiUO#Uq*1vyWh_$E5y9B&GeXsE=iDT7iAAlhm@1uZl7$=86`WK~lb(G!3BcQ<BZ9"
    b"WPPm<darYdJXGzu@=;2f%Rv@#NhC1OSa}=6vf3`7G%Y|3^()!B3BM)3+j8gtQL|<E?r=xC#cB-ECRKBaVezJ<_FdgGbVTn0uJWQz"
    b"6vR;qi9@9f;7+w;l3=T*Z)Xp<<A9YKsb9_JXGKh3iC;Bl|0q-C*$l%_-j+&}qTlw9R9a+)SpnwR=wEzvuCZ@BA`lS%p=P&325Pc^"
    b"ZN5*}1PGGMvCm3>@YSRDD*w?}){Lejo4H_ovYCND?}tmN>_nJU^--UVB=e9q4)yOQrDMvUWavJ5q7(E)FF`9!^qDa7nq1Rxd|YkE"
    b"JCDdE52hB4Xw|FIe^po{0VCRs_}Y8NqlWXV$g1xJkwCtaP?kxJODQGxyQK9A8^3r#h3fHGZh6Q<U{hcHK*#MnfpmA<zD5l)ub2St"
    b"YG;%@OQJ2}yO$l0hWAv!waDcNAN$5=-*%GNd(F|{-d%I=w$b#6y&W~4K`EP=50co<bGA|9QZNVM@7dp#nk?^k#qaI1wWmNLy&2}G"
    b"z&(|_L(niOYM3U01|gjkG6EuK><NU)-3f#^m~`4{)VDq)Sp^8eLh22n^c!H1drm<kFj0g#Wau^&BfzSL0|l8uF64@x6g2&W<05-B"
    b"`Suy|sM3TczcoFE1CLO-O2Ae}YOb`ivM2Kd+ppyo$;Ep9?blSkKvNR^4KyvgD3DeFI+3Ow`LYJL77Y|L%IU8s-Ab`kauV1(%%`Nx"
    b"o{?T1Rgj*d@MS_$N|gYRq5%sFb{r4Cq8y}55?!UgFR;8)c$9v1;i-c~(;bLi2KlNf=c{l6P5@h)IAzM%jjJt0X3A9UY2k7J^@wm5"
    b"25#M-$|Xnac&VI<x|=iRFF%H#Y4!{IEQ7(9k0Ds&$Iuvv5L+82`o@)E41SBiP>~X{bLD!LO_x;Waw^c}Azwp`)h>w~b>G`(u9pZW"
    b"i;_Lv<WWhSPGq~f^IET}9U51KI`nd5`AeQzCiBglT?Jv7(Tf_hC|;z~rCJ>vI9R)^?yIXGP%#d+gU<sw5`qZ1Z2FX|e8=T<L#`<|"
    b"R8kplB|vn)YL<+_``{GH1E|*qegv7Cx^~?f*l+>yc;RMZ<k|Y!Yk3a~i?o6Z3v_BZ=~wbvNGL=xh$G)ODF*_3q25^^K{Z<sXnExx"
    b"?0*dKhFN5wBba}fiaA=&CVBTp3Af=-<Rp}#quTHmvi2&Ck0PQ>@3z(L1}CwJ*JxLP4Ik=7RtVZIq)?D=T;=J=8;!*C`J(M)wKEk|"
    b"e6xjE*CfR(c3fLmkXvs)$+lBFfU6o->%6tGmhu%lC|=N{+upAWQYVXQxi9LWw6B3G$}3%}ReF_L%H_N)lA9gL!1h9kyU_Kgic!x|"
    b"4&Vz9Xg+>)dj=(}puN#*UU}TY$T6a*r#^dD?r5>PIsqi&B=HLRTQ=+nfB2S+`3C^jtga159{yR=r0}y!g#D?NWE7sMuvw%PH52SE"
    b"<EfJf0RbMq+Nd<AR%bE=Kaxg6TDDu3+)eO=w_$r_%N*zA!QM`EtLTo(g?%->2D&3{Xk*8X5v9n@up9+}O_z)v-cnv<wVS!9e304G"
    b"ksF@06sQE-sSRzSis-MlwZN6dGM>B&EnhKj=_!<fezp87?6>U)YB7xd%D$WM?KtfSJPplA1icC~VV@1G)QwYSRIj?pH=iKR8AWi1"
    b"`SNX|5Qv8<0JaesU&kp-0?(Tr8AF;k?o8y4Ja+M7x~RT!s?HLSDui4Zb8$|c<N#dE+__v_pa9tydjL)>09AsoUupB`n4TYm9C+yH"
    b"xC^R-6#x>UJF1p*p#+qYrWPdWsCa-d3LkcaZ@>-z3>ayuB}WRghvUId7(iu(Ujw4n1g$sl4L|<qrQXUHYC)qD*QOOaHC*0$P#`7N"
    b"YVB$|f^-ks-N+Y$Q_q)B<)S3Oa5%ts8zE_;TO*!<=P+?(;O0S`no|Ax3@eo|n~X8hH6ZcrNUij&S#GP|S_2!nh67I@1mqz43ysP>"
    b"r<sVU%V8Sw?au9hjRxbfLHEaE{5`PDG|oPZIJIfUFHfGuYVO3PIZ912#g5`^pr#zR$wbpw>_bOiGm_iSz?z~B-ex=OYJRRJg`Cv)"
    b"P^zupG3y<Dy^){CXw8G#{2*GTB6)1S=Y?t@bI|)`1zD|CU3qED^6IX_g4eBRFyBp>;d*K8+j|2&cKPCr0&QVbC<lq#jld`cR}N)f"
    b"<^w+Mj)6Aaw*Xh23()U=(TX8Dbt+-<ez*i6i5CM`$it<W$eV;o<;I9kON?m>Ums~o9w+T^FZWVi6>X`=!oTt{wXBY&r=q%u6cTqc"
    b"PADo4m(bds^&rkOB-?7eq4@*2goFD2r!>d6gOzKuBYvvhQ$lAnp+vIzCJDMBV0Gt35P2MJvLu8;wbU{S*v{TT*_Rnc8J}x<S4a5g"
    b"QlloZ4foj5X|I?Kb~!tFXSGNvkJluny18Ia*hx9u@U|TUY79F>V9~=?BCC>~gFNj04^T@31QY-O00;nsqIO+Fdo@mF0000W0RR9U"
    b"0001VWpi|MFK=^mV=*!^FLGsca&KQ^VPt1zE@)+VRgTLIz%U3y@0rF3De68b-hYIKU)peb62?3rX9x+XVJK+{kcG`-0y9B2_zL<I"
    b"h$WD#!FpAhsdW`SUo-2MLwt7){C%`D34XQjvnN0b!Y9CeJRCj=)~m{d&(-72_pjsg0#Hi>1QY-O00;mhq;_3%UsxHU2LJ#b6951p"
    b"0001VWpi|MFK=^mV=*!^FLPvHX>N0LVQg$+bZKvHE^v9RSY2=1$Q6Cpuecqc0GXA!ma^GyjTot;+NpNq#IW3KTUj7R<j`V6k?e42"
    b"%eyeprviQLTi^Q77x%gU!2cw_r033%`tWBERDdOh^KtJz_uO-5B7`_rGTtik?2@9Hiau6UBxGia-j7BD8f3Dn(umG`LBCI<-%^@a"
    b"MrN5bX^~SY%`6Z?bUKMH=9JWVWQroID4myuHk9c)j3l;o<1<;!vUJ*xRx{au@vR%;oz{kq@Xt>3tkv?V&dbZzmaI%zDL4l|n(-vn"
    b"^9!j}I4@$Abvj3b*Wvr4li~Y!Bif~(JA{v@^N)FPk&7J?1F4NdL{X9FwGv%7A#x#a^@8ts(rp;NqoSrdGdI^dRkgmo3Z~N}Rk7W_"
    b"S@r4f|K^pyA~$$*O=VGQezjQKUSDMQFU=8VyS!afAWeGd<B=}tYm&9miXx5-)2=$5&Tp1k@aA$+r9Y|Np5KX8LWtYQG*>!AR!fE4"
    b"Y0uxWdslEUQb3I};e}z6W-1K*K&z_A&Xwl}C4kONHSSMfRoJwDZ3z_CWh{*f)44oTL3t_chFY0g=Prc-zC+HqR~hX&Q@%eIjTdgE"
    b"n80`Ta`|?Rc^<FsQW;HmmkI5*+*I-IyCPRjB$f*ZWRo18-*{Cal}rwSrKYYJ&1qIdACbW>2@X4#bA{Iy2sY~n{04)tj`#R>=~#Wl"
    b"(h-a=pRwXXr^cu}G({Mz^EBdp4`f!UE4#zF(w5G<@GD5_ESpOc%{(o}=N~4oywmvSUibNxe;O<wy;nQqEt<R<?`{1_Zv8ZAez&)N"
    b"y)}8}zd{J!(moZMgzy7ko|c~P09cNOE90gvGv-Q(wWiy86`bj!E-NhbDNUBXDtJ!}x82U@%bg_{7pa-8!&a0k_k^AbpJdfAY-a;H"
    b"AU}lzZU|hHv1hY27KeL(2oHV?U;puBe<UXK74`h(N_fKy5g1rsvDJ3f!H>OuKO7AY!^6Ed!-1IioAzA#$6^j0v6O>x@p|}<VntOt"
    b"uN#>g9Q{6^!xVwu{EPm~rOQGH%|VGyGez=TMTBZe(rA_{9f(^-9P_QM$DE#u?}vlaZSgry4!J}K^PQBGx;WEv4!%H=0(vWHe#>3S"
    b"#EYrUiQ{9z_&hiBq=3D9mBQlyx=psiw!U^nFX;6J2Y3&;cFF5?sn_>c#91Y>jkKwMF3V@n*aMV~YZj;%_h4=N!AvdU^h{O8^IZw4"
    b"MWjkY-Upf0YG3O@cM+_8u&l%Q&K-N}$g(0~(z;XYxOAG_t<k!wlO$aPS#hBN3jG4v38pC;%%gV1TeZxZV!qu@m{w3zjX%m%)l#b>"
    b"-g+%_ce7T?%dC(wOfW>_7rp+@r1hGy91Ae+Ord#Zg@G&VZ>a&fzP#gd;H2Dh+Q?G-ms)17zjdhzXSX3^rNEL{rrI7I`j&;w^vKnb"
    b"j7+V-2hgcL$F%IzU;k-yP1b>CC5ZVD`b`*lVQ8CP0vK)tHe8=x?$Sop?;Rb5Z-<A&6T}GR+nD=H`sS(ZNSuZkC#ns40L4XW2o;oS"
    b"ie+9AV5J|@f|Q|~|8U1eoM-vXHDEyc5H`OnBBM<8Xtody8VC}D4zzv*=(gSc>Ip{&3We?ZJ>`t7#<UWN01+zYQ-(;aO2zfE2d<xI"
    b"7K^7GbgZ$7Y6}^*ISJNnoD8?wU;Or(-~L^<Ka)xWWwl1%{CABe;6J}qImE5nIFfF2g!XLuFlp@T1dC?CtD!((G_shnLk(%d<NXi&"
    b"$D@7QV#3$M6SNt>MZm5eZ!h}WJNWv>7R^+gE?#_lx==~`Ct99W%CuY?@7y8f`-6kgK3F+HBYjEFpUCh2ywnPPSkb}Jn>}|Zm(xn|"
    b"8_UF15#17zN7E|HlFvjot_MAAgkz(rw@%_08senHdfM!Qo*3~yo8unr`RfAR+H44E1sdD@zZ81qWukCQjVy5;*(UaQwb5wCZFiY)"
    b"gW7-t%`zPQZqE*`>fzzG_NBCMIbXRlwPH{D=DG&eE7#*W(QY?Q++qXTY~ZVp7-m+sm<%;U!O>%$M!G;_nd%zcku~>+h_;*40veIk"
    b"Xx^DV{p}xQFMKR!5j4)y?m=^y0F{BaQC;F%<Tk39oZp}9y<sF!yM}q$2CwbTEKMw2pC$N@rSwZtKOS@`DKw5vEadUcHM*c?tZ?F^"
    b"GLyAE-&Kzw?c~=1YzwpmC2*aDwTioejs0%qoE4|pK#g1ClMry1SW52t6}5ZM-Sdi-h-Wth{X%@&>ZAfEoG8UL3b)G{QfY6YkDzj_"
    b"@=Bo}D%}v{JhgR#3pqKmw3XA;5<}(g#C)x`F!7`!RX7SgiOt=DY?0!s>~H&BTb})1`_T8lv_GL%aB7QguHzcG;0}zF0kDU^$ps<T"
    b"Z2%k)AbS`hduL!8+=E2h*lb@TXahUwAXziMYW30;*VE;+p^Z!NYwqiF6{pfQokW`F{jkuXTHrBEF2WdxGd}e%Z}azI78P?GiMeF%"
    b"o(@|IWj4J2maJo1&39L*&G;Zy_n{}y=GsWPWI=wep@5Du88Jx8-f&!RRO{)9SwNSCcd&QzywCraqZW8<G26uJe^5&U1QY-O00;mh"
    b"q;_35p{&g(1poll3jhEc0001VZ*OdKFJowBV{2b^aAaY0WnXD+VP|D7aCv=J`)}Je5dPhN1><6n)JpOrk9BSsph&wRK+yzAF>L4p"
    b"f|e+ot3;|KmBbzTzwh{v?K-Xv7?Q}l@9w^PkS~r#omQhc7b7MfP`ffqDUJs((A~|uzp@X!U_!I(s$|0OiZeAsf82b?j`MLQRaR5O"
    b")L=Lq-ZENdQq(I{NMR@!OpR)~lAS@VVpYu-OOvCw=z-R}+{hrV(Z}mgXfCBev~86HfgJD#ylJI^HMMA|(yagfS4%Odlx$E-&9dfm"
    b"6gF<)vlr4vb%p7_zJb)>?)~Mb>sx$wdU||jKdwK%dwcsg9zVSv!*5Ws3UQ%ZRv5w?x?pih4Na?>>Lr=44AXcz{_WSv=`?+rYT2oR"
    b"k&3J4kt&8iO2LxZ0Ktz}XlEA*h>QyqTd8z7$tTlc5Vk)>xn}53T6gTdQc}gkPUx<+j<Yggp*7am4(O|RK@FE;nDi!VCY-;?`RQaj"
    b"dj=T+9RhR!a0zK*D)O3N*a};<&$E;J9tzgh9?zreySvLMb<b&(>_O(jClu78<R=VZ9NDNNM1>PP!U6aI3r+)dZE5QZ(V}3j(a6=8"
    b"RfU>@EU6W8xzca!;?&mC7J0!R-BlHT@^PNcCYwm-(Ldv;kJU>d3AV&4emFm#+V_Wx$@C0W_H84S>$c`5cIwIJ@%^D>Mx6lv8!jyQ"
    b"BOwL&4V6EySpW-8E=vVDOyR#U%d}7h_9dKmqNT+bVhcWwF0QVwqSO`U<YdjZjbM6qjy=XXJ{`Y4kSJdO$XnW^%=SnQc8{mAuLzHJ"
    b"pB(+fli&v!vmER(7z|zBUZRHUhMHo_oHvj0*s|<DF7V{+rSH-M?zePROA3v_zp?0f{U2dyfL9)H56ZUo9<O#uu+3x{fTaUqdm^M|"
    b"shHLfp6@8!S3F`hpsdG_6K0~sLE%*#d*5GqBC<&`8u`~GaN|^9Ojf*xnY1;ZvNe5uI9r?NVR%`(!QMp=uqQ00D6Gf_rfS;iwJ9{("
    b"?k$gv7ECtGsIAuTBZts!w_985X!mg#+IYvPW^h21c0<?F1a!qrrvxf_Vd9+$LrPZE@GSApM!IfIHz)`g&@ef175(Qjd~*Li_iv~7"
    b"v+=b29_?y`@v*=4bFeE*7DrSUoJYw<*-tLgu#!_8Df&os=?@k{4Vl*xS_!7lfnn(?C4%NAn$>VD!9d%<H+-So89?m8NnCH(5rcoH"
    b"pq7TDk&W1{#2RUR5_=K+Np&nWaOyHJ4CLcJN6}7ty?^UWZ8^79cZ6!)0SViMn!02Y4Mt2~_+bsog|Mfh?lga37``^3q1(b)90sL<"
    b"imJI-kVmOX(gK+M@FH>Mg_2)RwosG=MjG&F$JVn3JciCYNnZY_>qvzp(cpdG9BI*ZL@~(fezvQ2LHB2BjZQlwVTAC4C|TEYJ8GYy"
    b"I1a%Kvs}@-mXG~jGJxa|B51=1ff6F5fus@=j#zhtQn<fM<!{vjvLeilTaQbo3&mUOIwqu)1tG~Buag5Y5V04BF>EV1O3kWe*j~7j"
    b"E%+VLEOY*5E*n7w&b}0GTC}T8f1Nsr;CmzMdm~DVrG)#a#-DwY+^0)cw>Wwi+TUK`3=m@nRM2_j&PU5`Rx;!JC=6+}&^Q=&4{KV-"
    b"eiMe;%$?P-y>RAb*R(qR@q%cjbN8A<MTE+Xlhmzm*ZXdVJAs|WB;~^1u<<nU4nS$bl?TO}X_;Q%xo3i?w%cKx-mSD@&HE>qOK?)h"
    b"umK4F15ir=0u%!j000080000X0I{Q(J<<RG02~1T022TJ00000000000Du7i0001NX=7z>b7gZcPES-xLq#rhcyv%p0Rj{Q6aWAK"
    b"2mk;8Apm^!cV<^F002vg000*N0000000000004ji0|5X4Y-wX<ZgXXGFHcibLoG*8Of54mba-@7O928D0~7!N00;m803iSas}bdF"
    b"5dZ*fIsgD300000000000001h0go^M0CZ(@baO9nb8}-cGBPh?Z*6d4a%Ep)Z((v|E^v8JO928D0~7!N00;m803iUZTC}iq0ssIk"
    b"1ONah00000000000001h0XISb0CZ(@baO9nb8}-cGBPh{WNcq`bZKl~Xk=|^FHA{8MNU&iElo*OP)h*<6ay3h000O8001EX&;m45"
    b"B?SNgEE50#D*ylh0000000000fC2DC004Alb98erZ*y~FF)}hQXk=_(b#!TLUua})X)knbWOH9*Xkl({Wo#~Uc2G+J0u%!j00008"
    b"0000X06cE}{kQ}G0Co-l03iSX00000000000Du8rN&o<KWpi|MFK=^mV=*!^FKJ?Bcwb^~Z**U9a&KZ~E@N<TP)h*<6ay3h000O8"
    b"001EXtuWe;bpZeX<N^QyAOHXW0000000000fB{uc004Alb98erZ*y~FF)}hQX=H3=Uu0!sb!T5@X=ZOOb9PWm0Rj{Q6aWAK2mk;8"
    b"Apo1j*&}=x006E}000^Q0000000000004ji2vGn4bY*jNb1!dmb7L_wGB0dtc4c2}Wo~sYaCuNm0Rj{Q6aWAK2mk;8Apojn(ZcWn"
    b"003bG000{R0000000000004jiyl4ObbY*jNb1!dmb7L_wGB0m)WM6G%ZEtdUE^~HJO928D0~7!N00;m803iU~PJv1j6#xL<PXGWP"
    b"00000000000001h0p)4{0CZ(@baO9nb8}-cGBPi3b8}-cGBRIdZ*ysFE@N<TP)h*<6ay3h000O8001EX3}k7)AqxNi<Rkz99smFU"
    b"0000000000fB`jt004Alb98erZ*y~FF)}hQZ*y~FF)}h=V{db5Z7y?mP)h*<6ay3h000O8001EXIyUXCdjbFemj?g<9smFU00000"
    b"00000fB}+=004Alb98erZ*y~FF)}hQZ*y~FF)}h=ZDnn5a(OOjP)h*<6ay3h000O8001EXnIi2U)C&Lr%^v^&9smFU0000000000"
    b"fB{L4004Alb98erZ*y~FF)}hQadlyAX=Zs}V{db5Z7y(mP)h*<6ay3h000O8001EXclKeN9UA}u4o(078UO$Q0000000000fB{*W"
    b"004Alb98erZ*y~FF)}hQa&>NBV{db5Z7y(mP)h*<6ay3h000O8001EXG6kn7_y+(0Wf1@XBme*a0000000000fB~+x004Alb98er"
    b"Z*y~FF)}hQa&>NBX<}t~Ut(`>bYF0CZ(?OGaCuNm0Rj{Q6aWAK2mk;8AprbPX$Erz005H<000{R0000000000004ji=)C{{bY*jN"
    b"b1!dmb7L_wGB0yuVRCd|ZE134E^v8JO928D0~7!N00;m803iV8yNxGr1^@t*6#xJu00000000000001h0hGf40CZ(@baO9nb8}-c"
    b"GBPi8Wpi|2V{dJ6VRB_(VsBw`WG--dP)h*<6ay3h000O8001EX<Uo3TNCyA_XBGeeBme*a0000000000fB{6x004Alb98erZ*y~F"
    b"F)}hQbY*jNUvqSCV{2b#X>x6MVRB_IaCuNm0Rj{Q6aWAK2mk;8Apm6tWH-tL002S`0021v0000000000004ji&d~q>bY*jNb1!yj"
    b"WMyw(X>N37XL4b5Wn^D+bZjqSY;<#ZZewy`ZC`9@Ze?P1W?y1uXkm6~Z*nekc2G+J0u%!j000080000X04ejB{67i+0HhZH04e|g"
    b"00000000000DuAS)&Kx>Wpi|MFLr5UWp7_;Zggd5a$$63WM6W0Y%g+kZeMeBZ)0mQGBPf3c~DCM0u%!j000080000X0B2nMh}Z!D"
    b"0Ehzs03iSX00000000000Du8@;Q#=1Wpi|MFLr5UWp7_{bZjqdaBW|0b!>EBZEs{{Y%X(lP)h*<6ay3h000O8001EXW<+2YDM<kU"
    b"8V3Xb9RL6T0000000000fB}u;004AvZ)|ffZe?$8b8}-~a%pp8c3)y;ZewUJaCvu7O928D0~7!N00;m803iT5FzN{T1pol_5C8xk"
    b"00000000000001h0r4yX0Cr()X=Gt^X>V>Xb}=$CFJo_WX>DI&b}=q$b8l`?O928D0~7!N00;nddUjo>g0X#+4*&qoE&u=>00000"
    b"000000001h0VXp70CZ(@baO9nb8}-cGBPh_VRLj}b7gaLX>V>WaCuNm0Rj{Q6aWAK2mphkc3nezHBMy!001BX0012T0000000000"
    b"004ji^+EywbY*jNb1!dmb7L_wGB0vvbaHQBVqs)wWiDuCcu-3L0u%!j0000803)P!U2|Vp8KMUO03H(n03ZMW00000000000Du9N"
    b"LjnMFWpi|MFK=^mV=*!^FLPvHX>N0LVQg$+bZKvHE^v8JO928D0~7!N00;mhq;_35p{&g(1poll3jhEc00000000000001h0d-3P"
    b"0CaC}Y;!MTXk}w-Uv+R~VRU6*X>DO=WiD`eP)h{{000008vq*sHwXX#)ldQe000"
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
                   "Choisit un firmware OSSC Classic .bin ou .jic. "
                   "Pour un BIN de simulation NeoOSSC, le moteur rapide est sélectionné automatiquement.")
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
                        choices=("classic-1.8", "classic-modified", "classic-old", "other", "unknown"))
    parser.add_argument("--firmware-installe", default="1.12", help="Version actuellement installée sur la carte")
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
