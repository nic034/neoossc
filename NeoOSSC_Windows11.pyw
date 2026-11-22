#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""NeoOSSC Windows 11 x64, émulateur et banc de recette OSSC Classic 1.22-aud.

Double-cliquer sur le fichier avec Python 3.11+ et Tk. Le premier démarrage
prépare MSYS2 et les sources du tag officiel dans le cache de l'utilisateur.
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
COMPONENTS = {
    "msys2": "MSYS2 UCRT64", "git": "Git", "make": "GNU Make", "perl": "Perl",
    "g++": "Compilateur C++", "verilator": "Verilator", "rtl": "Sources OSSC",
    "bin": "Firmware BIN", "jic": "Firmware JIC", "engine": "Moteur natif",
}
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

# The generator appends PAYLOAD_SHA256 and PAYLOAD here.
PAYLOAD_SHA256 = "3ce3abef56aed5e4feae2d7b95fc8c3d6104736bf565c45905a0abe41288b030"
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
    b"*&q(?jZjs)LXV5Z&E8%fg}IR8ai@}RP)h>@6aWAK2mk;8ApigqqFTrc00878000^Q004Alb98erZ*y~FF)}hQY-x67Uu|V>buMsu"
    b"wOLzl+sYAs*RR;K#VN={Rz%5{*a!pU#4=zU$8lpfK@kT6MXsccDUydvSrU8<<f*`U>+Pj~pg{Tu`d<H&{F2V>E~({3N=}RFK^N}K"
    b"?Ck7Zz8O(U&-g7P0T)T=t%w%|BxSQWW5kc6ER93_jF_LXfMhYrri_Rz_HW4Ph%I4lNATG^^s+eZP)b`ZK1<>>BOgT^wZ>^YBR|dA"
    b"oDuzaFiWykn_R-rko^u<6j3%!nHTVAQV`y<C~K1|`CQZRSs`Z@M{yQM+;6omFHX<T2XBZ==+5=^&rd*ymLGaT5IopRbqI0PBJc{>"
    b"m<)$J;@NO$2^Nmq1my5BsPw2!63=JuRXS(3qQ(~zbrcQkpuUtBkqegaqr9Na=$fas>@p3QG64#C+UgpdAsgoR;*#??s%$XkDNsnW"
    b"xCYBS2|T%PVWg_$aq7*O$eH3>mckap;%T>47)w6WmP(RYn=E*cP1|J3_+$$Alk+Bg$wFb+Z3@@MQV=$#7yH-Io#eYGcZ%`;I_mB1"
    b"T}QOTB0mn8MLpqjPS<+!F|j~<+!T!DrI}dpY-%a7Hi=UbvdDr}n|$ZW@A=YW(kG9Up75#mE5zn6;793Q^31KA0iTqajZ@((^|)Z<"
    b"tryPOAWh@cqNmZV7jlRjus)nwJ2WG&FE3w`TOP0&t|DL|ZN7%bE^*2Wl^X$qQ5=U>#n??gYEj8U<!#yPdraam)Ymwgi#G9Be#qK7"
    b"(uWvh5CUO5G0qA%fF_cZWee1uugTLwKY$h3tpndWA&;0aR%3yy?>`g|#&9KRydXRRJ4O>`^}7|r&pdGhJPvvG3@J-%=q|Vwh#iKK"
    b"@Mn_$PVu)*ek%nW)m*`k!}%-{Wo=BYcoeW@n~XzmB2YaR&1Woy5VOi#wktc@^}VF^(3@d5JnSRV?}5Y09pHzv-^h`%B{Gaw8JIBN"
    b"!=HMocrS$=$@j<3{s+4gFcnXJvfDqPb_Xsg<%vbFyTow6hVys4Bw<lt$<4r=>bS~i1l)}g+8_Wl$r;D=PK$cq{cz;$-xE?ia6a4{"
    b"%<G&6p3z1b#Zm-DX?7=2Dd+pnttZH`t-+H!i<H9^(c{z0i?bJhAQbG3MX3|aXNj=xsB~<4l!pQZUEr70h=NM+9p3LTpHN6tc1`{`"
    b"oQtVt*CQj3M6DUbqW;!ETgmbITR8?7WT&3ppF^7N^s1RjrhR!JbghGK|A6f{J@N!@acLQn*1_8bG2O1S<rpXx&VV1A4p3B_$Ouc&"
    b"y(n=VE{1|Zg{vscvUwVj9mixcb5fZ+OIP)fx?!ulkSWg2gk?ie#N%1zcG%KqiN+vxL0Xya21gpxH-lHNuLj`MXy1F%UEaaoN8R1!"
    b"ea%0#ELd;V#OLVbk_o}%=)#LwxDlN!AT`8`Hr(G0m}Cw>EHzWK0z=sikFfA~0=}*jsw_i#DW`<>a@oi*r5arFq1u(Wdi(OCp$dlT"
    b"`d67uqesz*To~dVu^k%uVJr|3y5z)z^i#!FVjgA^tCXH6DZAxtG2}CE!Wy?$WhuMqTtZ@uCU3pey2V=V(yBvTN7X0Q0<HtDN!VNP"
    b"839R?eEIaZDjTHhY%Vr1KKzm~xU(8h!nMUqOcg56&-g9RRyCs~=w-+Z+$R##<(`#z0pf1ga(ZpD-zNCs^lZD#iYWKS8uKu8=_t;o"
    b"kPz4sRsw~WE5s`8g9nWHWS%ms3yv(Il<QPUp$e|)oF=*qpwGxlOUg^$8cAo8^1uR#E^MfDSbr11<HFfQ#{HX>OWA_T!>?Ra@2Op}"
    b"WD+lOYyU9Mpcq+tleR3!E`5D+LNy$A4-iR(oQ+)yWix~4qlrs@bNIBs-#@19#<FX?#z4H7a+zlRcs4_`s^E+#laMuOrtU)kwsdL8"
    b"#-_WVmCn2o3(FecdMWotA#)4QwQEA8L6)ww`zxhs=giFkRvtt2yY%Yj1fXhg5~Dvi?B+%OG)`R_{aW=^1hvV>xxgZo+n`|!<+967"
    b"{;H(;DPxhkY_+xYFMW%S<Lo&<peX!xe0V$<?9to{E+MOOh9Ljpb6ksADR=Faj_H-TA4Veg#HIAaQtaVTwmCkoH_3Ml`5?Z@y2zTJ"
    b";>CE({VAKL<m}~fZpQp_O6+y+^2JE_q`bh{&)Y<Fh~ld8u;puOh!1J_ANnr``-i#Vo#WoqE{2?REvw{PV6_8V+wf3F^?vObdARqh"
    b"MwTs?&}HF_i)<7x^$F{KTsV2ZIG)q33o{eu(y(AL6xevDIf}_|wfFU0wmzE!G+pCtGXUq1-LcqM7Jc#70ZNK*-DQ8!I|QRy^c6HT"
    b"_;{ut?;gv?U;g-KeERz&r-sLknG8w)iloQ!BGSY!a~Xfag)<e4xbPxh_zNz)LHp^I{mt@U|0szig3{EEk^|4;d5Wt8;d=?wtAk_1"
    b"2H3-e=(TMGWN1SOD(K^K+mxXof-r&ojKnA|0tm(8;#)&c2ar{g5-w!Jj2v=|#sR)SqKbT`WC5%S0Goo^aP<Q~N1#iVf8EqAYS>u9"
    b"F~-his8!Vff0QV;f${uRX3*Z4%ri@#e-mt`BLM6-v{hQq*40zV(FsT2h6*HXO(2$Vgd?BZwpj(EU}KrWY}vQV8YxuM8FAT=KKqfa"
    b"E&wWu9fa!l&w*1)Y*omU6xvM)EsMT;H9Q`i4Xy^mcc<sauir@y4Mtgw&l>}_w)$O7q}m{3>H=0Cs#2xlJf2>T8YNI;t^{e-X`=z+"
    b"6j>8`?BETexJv3#It+D1whUz|D@bkbyqb+-M2LEv`W`T-W%S|DPd>HD_wt%FiT$DQz(Qp`C@3|7N^;(`>;17yt9oE*9nYs&jWZ}f"
    b"RMmZ395n1u4h9(s4Qi~fj=o6Khks_E0Q%&^=P#fBL5mwK!-;}jfwVQUMN#0s(BEUN3>w?Tbp^<qt7^Yh9*1Z$IBfl(6^V^HX&if="
    b"!`0sY!QP%z12KjnF4Bk3i3ivb`c^Op3BP>$`@?5B{s-`|#V*y3(45Re)XzqNM<NfW5wZ(9GP^{Xdn{wsHez1=KVW5E3jU-Z$RbW}"
    b"K#g=FTuYg#UEUw^OW;8|ij<OSylh4aO3(qD3n+NkX0A;mYC2Q4<e07W<rOjv{qvE8{6MQh4-e12Di{aPn47ZH0&<jCXfIRMw}i-s"
    b"@X)y}U?4nR87_yh-4sqmpN{6Nuj`ntWumHzauT6u66+x{5Q<C<!mI5(v`itBn|{NX$nc+h8*S15a$F?qU3CT>Ni|(k%>L?pauD9e"
    b"=`RL?RH#OiLur|uaQfK!7;`9($ZFS1aDh1k7P3sX+XySpkL#qEHely1l^^8*Zeb7-N(j^|WNDOT{ZIH~V_%HCUbK=2?x+E_tzaBH"
    b"K<K6{A?Zr>XB(t36PeTPLM{9EzsLzsXA3W71o}T8kff+&X6WjTTa}~G`W8h;E$?f*p8edZY}RqUzuzhs@W%vUN`vhGBgQifBK6!-"
    b")5_|qznB_ayBw@_-(HJ>J1o+p&Snj&mPdUmcuhs50EIbv&CHvokR_rGg;5T8N`oAt%Xk#0GcRoTJEZIhn}&d!Zow*se|Sort6b96"
    b"sOsSt=+S*ycRiy2b%&Bc?M*gO)$%LZrMkLx>RA%;Z5hX$gse?0=d&*T>KvtfPnF^Bw&IY#iuh4gYD+k5tb69Gf~!D!Nr{cXGgld`"
    b"bTI`?eTu&=D1)AB3c!H_xE2`X;^I}s4A9?(^1oK-mmFv!rO1x#p)CBD>cBa)$&)AKpw}%{)qp}S?;fb--KX6qyjn4>Vi)s~@NhtH"
    b"$<3vsDK(xGNBNi}Y=F<r7hc~hcYrGFto1QXceSbiY9Y!9y?NwM5duO5LpZ1tOyi#>a;5m&18(W+M(?S&%6JB5pyw=>|LU8i!|C*T"
    b"JKj78_4%mX{C}sIwkxcAq(2K-d4w3zl3D@{=HNA0Tnk-8DMPWD$D=Tg6a7@T<9fI*Q)lZxP)h>@6aWAK2mk;8Apojn(ZcWn003bG"
    b"000{R004Alb98erZ*y~FF)}hQZ*yc{ZDnn5a(OOuc7;=6Yuhjo{hnWO3mLPwxN(wo>yie>S{Q|vmIcPZ1fy7IN7Rv0Np3J>|9z6J"
    b"IQEuq0%Pmm>D|-4^JoOihwC4~ElZFq3~nfL%~FPP245d;gXviq2pQx=qwI}F@C7&InF&d9NJPO+bVsCCAX3m91f@mt2v=p23yyH}"
    b"9g+=^F_Ds#Ksc?pQf$w9TS1E)+ql;Qvl!nM8lveeT*123h@8Y^*n!3tqeOSZpKMf8La9Wh+K{A1PV(5v{%EuJ@<jGt*4gF*c@2m{"
    b"S3H=xgHJtwULnWO7Pmr{5QVdGIGL_ma3#zYs>3ATlTyKFZzmMe3=cJZSYyU`l~V~y!Lus-CSq4ABzVlUK0^r%77)(O>k{72s~v-P"
    b"Fz%i>a5epm*vfZ`qo2nvz~s$341XB{wt~w=)#K>mtzn$Og}V}RdioBo%YWX%aa+2^oOy#j*|-zpz*Zge)ML`?jEk9{&ak}TZpYiU"
    b"g&(Fbcqoz3*dA*Eb@I{O$@#fcsI+7}gOuf_r(2vm0ZcRVbNp@OtHCqL3mok7LJ^rMug_5krIJ`E8mEHm#cS0cHhjJhgVY$1d*dPW"
    b"@0e1y+Wm5Q1zBG1Ht_BKuJ0dPIk4)D&W(3q7&_Vhf1Eq%Thj~c&_8`^GEX}98&FFF1QY-O00;m803iTt7-i#M6aWA!OaK5M0001V"
    b"Wpi|MFK=^mV=*!^FK=^mV=*!^Ut@1`X>BfJaB#&uYjfK;lHdI+U|p>(MYJr*k2rp%vU8cO)F!*BB$L~!Oio3Uki`u}>PSkK*3tg<"
    b">&A<Ck<#3kW6i`Q9*st$(JwS~dP+Wj{Lg=!yiX#UmGtCYOtUJPCbYOFfBE?S<ZLiJ$%~UTtY~rYA4wLa%b1eR*SsvF(Re(G@-mqZ"
    b"W*x0gR?X==FE&_LSKfx{V_qcHY<{m5MzbQ%a=m0)Rs{`>MhRdLR(YY9L8~Nt)Jv)v^o#Eg4o*+W#{{sWQJ%#lO7rLkS<oWM<B}Bl"
    b"GK*<Us+?3aN-`Q2w5&*yRrHY-1M<t8kE9Iei<FiGst{I~BHRs$lgFeA(*gMc9rI<iSXSiY`}ZVNgOpE670s|8$?|!Ug(;~L`1?ra"
    b"c}&xCZ~z#U6<se1vV<Wo&nFd$7Rw38j@*&6m&3D{H@;>eEhmd)P1CyZ=<?!X_{wOVmC0iU)5F$JNnFhk=GA$?3T8BUoK;XVzC3Rn"
    b"V_JlBT94rj`$B{LLIZnqZ~#lPj4JXAqs8+9fk%Pny#pZl8k%C&L!PH(23=v4X_%Ij7q9XJ(2rMP7SV1`fWb#JJ;c8^subao{vEG<"
    b"ErubdWK6E*$B9<TJ8loQHM(DtIdA|hIldHrykXqodMciPM8HJAl29tARc7I$oaIPdQ3+*LSYW|Wn{TnqGUNv}WplK!>ehU*iBj4l"
    b"Y?(ANBvaBo6kvL!pw+U-<d`*Cc&~5?Y)(@^jp7s-L?8!4?8bm78{I1W$<Lo^@^|F7cYpf=Sbcc&4|`02Cpy;<MGHlL1^z_qHR_Q+"
    b"k*;XdhfldSk|Jkgq(~Ievh1qwd^#;@6>w@kfjFT--FOwIOYyCfuqK|`9|;J7HIRgZ1I{=%>2b(F>s@7y=n2cJC?Oa1HRHPBO>>`-"
    b">eJZjmRzbvk~;VIq&vEV?Izlska4fqBS(TMO;ED0VoA66rN8&~pb2T042;xRdu7*h_LCa~IGV4*jnl~43wq@ixT>V)Q0Km(<St{Q"
    b"xP#bRwG9oB2YxKvQ9;+_PcU|TeGUCV$kPceioED{e#^?`Vv!dWDj6nGU@ulho^~t})YR7I%87mtBAOf>5sf2E6twMK&XQ@xl!3_~"
    b"=3q*UNtQYy|5l==%Ne0ZZf`j_;Etc9uI39M`9*7XV<FW>>V|dl&E1)<CS5)Jw6*2V&?n`K5Cn;U%hoLyh6bVWBP|11{V*%Ts7ipg"
    b"AiOv8hdjmN)#9e^6c$Cexdp-m<l>$z3c5=2W%>MkG75<K|8~o}DUnk~6DCwjR0#o@(g~Us;ww!u`mmg8EpALXn1*FFNeb4-tmcXX"
    b"@Lo}_sRhVzHFCbQJo^_da;@ANrg(gq%)$~C?Ra!~IXb%>Uyhd6U<?;I9ZSJQ;R4oxP6Ykr<_=^<Ji)2f#S7q+ViHqR3K*bZ1w3H1"
    b"QlUlp5_kFDV5`M##3M4z)0h@L#V6N%&AYrDluzfB6%3+s)d_gtBrmV8AHaqyHa(L$^lqypruig<9g=5_y)|AIWYIxX^SFd%ozjAW"
    b"$-~IA4<wks0cEw=6Nqg~u$iN_Kh!753gjZP%GILRD)zz$FfKqK<qMi2y&_7c37FBk+~Z?`{OGX0i!#8?5vD;(S2X=S>(osRWb__r"
    b"FEbGkz)0X0K!YHRV=&{(;9*k%MhumJNi74UoDM=;2b%zxJ&1=vJPP8mIX3VXZ&U=2!Go&X))p$xq-&ZJ!YHwg5X4(2ItaoliAZgJ"
    b"bB2v(Vex`wV0@R~z5{2Q60n2oJ1b#5+1rY}Ey5y9Q!veE=BHH~(@rfbO*2Oduy1Sv-%-gj^rZ#jSvi~z{yh$k@efB>bgzpgWx4_!"
    b"*8H9w*YKQ?`M?gHAC_`Qn||jJiI<f{<u=QY!(a=PphuG{=>>2G;6#Y;BL;X7hgCR1u40zndORA^p-H+!Yz9J*31sLczZIB6eH@pd"
    b"2t)5;>%4wnDGb+C1dPVRVT9(oiLHbFEn#iXqMiW+A6twg37d>TYqH)k03WE5dad6l_vCyy9J*7tx3<Mn+)b&!jlo}&4*u<c4DT?+"
    b"JMP5TgZnoat~<<HL4h?xQ|i`6U2COyRyBE`djPl4lV1n`kW{dq@ZX-oCZ>_ODYmuZ3yXOz%lGDf*Hx5`nx&FKns*OPb&Tw)G%<Ye"
    b"Ic>^GR23;$eq(SKj{KxBAM7_<O_B_uuyqA{&SbPc*tRd6P(#nz`KC5&CWE8U^obxonjn-#Oy>fbY3x|mj{RbK1?IM}TT3~h4Y_*&"
    b"kN0C6OMd_d$9Arj9%7a+tI1m1T(WFqm8ltkk`z_m^_Lq!S~0*Zqv80hr|)000l1^1Vb5x}A8hD49(t6?R#Pj=oV3=#;V;yq?VRPR"
    b"7pd>p+WSU(XJIjiAq|@qScHcU@NL8V>+x{EJ@<$9lb7kZ(QI;)j^cz_d5*m1=Fr-f$;{>i_P`ar^sIPYeTC~izPRu%w+&8fX{<6L"
    b"y2eNm63wBsHqF>OPnQnX#@o7H<43eo=#%a?a-V`M!fK}Zg)16Wd2x$I9JqzdyRzIr8I1)`OvPb`wLinZ@-lXOGo})xxdgVInpn-s"
    b"JYc=Qh}5AuB5UP{5KYQ3?O)?8)&cmB&&eO4(VcC^qg|w)$2D<-GpspNw;wOT497P<B60^|%qFObZGO*ya|}z~fHPnlrppP;v~m|*"
    b"JMmd2|DxSq6AFVU%}c0vtJ(HpZT54I_@-rkBVSeeWJiV+)gqA0Y+}EDdh_8e*)e@lpz)A2HfR>7?huMK3%W=*4KwR<L_nd#Hf9Zb"
    b"Xh4X!<_Uk*CrIL?1m?_OlhC+14u+51CS74kAO%pqpfm(?^3{deS#2e){aES=5G2F%mwwHPv0u+-laFAEutXAdO(utzvw#e}5h!z?"
    b"TKmd1{ynCNP|$)9S|MoYhF!+@y;@EY)4n5T7!j<yzYs9{^*DBvkj?rV2Y@~q$}^5AUr0^dxAa6A-PZeRN9S=<XRBYoFIUqn*A})f"
    b"7D2#(8o#_(0kByPx>X!H>|+@4NQ5FjR42H%i=M7C)IR?3;oaZ)Hm;o<qHHe1EfMAWI3;!KuIbFaCddDE3{J@Lr{kV)EasDVq(puC"
    b"l9f;LSjiO!ycXZ&q}wFI+jT_?JQ8I@U<aZgM*hiU0y~Q>=>IHfSxNaIycdbW_TT`pBJ(iGy7&?nk5Ry*CNJ<~B`J=0VkJ3bhZ6#f"
    b"IQgrJjkbBdf~kbZ+iZ#E^Dv9w6pv+>gJv-86E$<)ClAZ`k!>|$8sy6~#qO(bXWyN^y7_?9$7nV-J^yaEWGX+)!KBY3XvG`fkxrJM"
    b"U{NPvq5ny^8p&FiYX_7nQn=GLE?v`TiH^4%{L(*onye7Nx;YN;5LVF)247%oPp?GWu!kONW4c{x{W4z`;L5TQFTS^Ge%+jsd<dEc"
    b"OkP@a{YTGQ?`dAZ>H~3(xKsh==Ur`?siY-x5W%=%X)J`|c#ir2z58xKF;AcXX;Muh0L$#X7x!J(9ZU(dA@ZsC?76Xn=FRagTZJiD"
    b"a-aV4=g$ITTTk-&+!1va%Ev)Y!!0~MSBExQ<&amRdH&PuW7!=>yu%d&<0a$oK1GML5u{mA`lH)J4te|cU)v;rXObkP*<&^9*bJaJ"
    b"Cz*$jf^kOejPrrzoDiOR^8CzOawvGRB6CQ%joxK&VacAiTPr3ia#yC{WzB?Dh;w7#6a3z1imWx`2YqVd5Q+uI`JBeOn2_Fv&{ogd"
    b"##OCZuwOJ7EEe;QhP|n&P|VkLDD$KA$M~f*OW*@|c%grymg1iU1x-B3OuGmx5|9wZgwL@KofdY%lPvId=dm%ZyZE*m^N_b_$D`hO"
    b"&gnKnv%={uRX#rrfO-^AR$mnba=TNQfo|^eq?Ty0e6I6#zzEzj5ANB{k_pJw1=ayYjrOB+D6WB;+QdYnjx})CaKrz|+@!lY4F?a="
    b"@<;GMU?LNtiA`AA(WL|%pfP=UFC_D1{k*k=XnnT9V8NeTIrt4&UP(`N{g$A;mYCCG=7X|^HRo5A)n0Jj)ADuM;o5w;c71i$5Z7pl"
    b">RT|fI3lczIYV1r6?W6409$WLF=flZ!paC@r}&=!1qh1DUNyO*yb`!ic=qC(r7MXOUp%kP({vL0h)~d!h9#YFlE+RoV_Bj)|6E~a"
    b"8s|-6gz$tqlp9zzVTozBif4%fPvCh><f*&{==wU#pLEuLnkB%T-9y9V0UuD9u!bq*3mq_90>cKJ$?uG*`yvL|Nu!_YdVi;p)z=Xp"
    b"->SIva$%a<*u?k5Xz|&4aYy^ee{jH7sG23^geNP)GNqI*Ca6TxuC^k5b1}0p6X}d4Pk#XWN6Q;LB_lj&*%?N7|L*Hs*ZpXT>!V9?"
    b"C@2ccVAI93GRWY)9f1cl-=jSC(9`uXuwAQL@gBKLq}Y_Lfd)AMg2Xec9(jN@_|e>GH;b)@NO*X_T2h7->$(rG7$N{X)zR6-F~DjI"
    b"k62!aay{nY6``gXApMz65^u2d>}~5L>nK|v83~VfQO4l*G{BfOI#{Dd4%0jcfGUy_J1D3adPI<zyU9U{779AHK+tB+CqAdAEDe{("
    b"(LQ~7uM{J=BLIc@IxMAw{E~-I4jv1hG%tW7DX<^x=M>u5Ao(fxQv%A0X9t6{7U~4k48Y}y=%NCNNHY@WI7kVC6uiEe%m5P-;@EWH"
    b"h`_FzKFr8aTP&K^RdYA0p|t1YL7#mhA6q9%`nI*?YSK^Vtuq&U`559&V!S@;@YpE+Qn0n<T6#}Kns#Mv8M#3HVjgKzC&smAI`<X$"
    b"Q#_bCRi=;^@c+$#G6rlJ!4)K$R+nBPcdx!}>{-Ym*WbUpkWGV{gE~@~&&}<bmCobpEcSZAj`y0|Gef>^e(4v%A^_5~-p1gb!JGki"
    b"v~j!$`S_LmAxiHi+?a<qU^zly>eZMA#7>&@^cV#i-n)9JQ%n|?g#Xq7o=6Jj*-H)KZ2En+Q)M^u%-xO~=5};9EI*t4Nl*8;0BsL!"
    b"S^Am5B5zo3oDA-j<ey7a2^6*nMH!nEEX8|Kp)lpQD3A!I2xS^X8tTHz7m1MKOXje6>@;PsGv{*|iRc%ui{o}mawwI^WE|*26pX&b"
    b"7HSAwmWakUg<n4YCY1}Dh`K!j4t14^Naw?{9QZ(eLbqF5StKc0<2*yvg_ljDS(pJtLA;QS<?0(X2Wf75GqmwBJ^hyL(WGqryrh9`"
    b"8d<KT783v>H5ucf5o>5{=uPNq+dG(BCbvyflDeD}!?<ZWveBXDQuZwWvYskN`27PhI0l!BU=)i!nh+Xrb(cgU$LI*ghBw<xe`*_("
    b"p8@dPN@As&HP660j+%$%554n4!<tAu<#_ij@s1hSunT4BEiW85GPMqh4Gs3h=%USo_*<TxJmrN<*XM^nKIcJygzR8l2I9O(;&>tv"
    b"59AFM^Tef{+wjq{;$_O6S_YAi7!P+*00hb#mKJ`J!pt9*RfYL>Lb}8QkTxR0ip$+yuuAC2*>ValOa8>Alf37KQ5trp;|e1W*@o+v"
    b"NS`G}tUY-z7_q);idb7u9l&<e7%(h8+_8`{La~dQf(m~Hcb!cf4+>H4!;+v=f%2XQO0e>A$u1R^DCsw_rTHNZh{WZhojwwy+UGvh"
    b"Lmo!(f(v-i%*U7Gq3bv{fj%@~8xH+GG!S(7H7Vv#c+qj1q+n>4Y}d2%pcS6vEofNr3nAc<P048Ytnt|u^lI;`2iR)b46pX2jbC!="
    b"4`be+GStxyQQN`ltPUtXK0iJiGKAPwJBFo-q5!vE9KYgg*^qeZ!G;GR&gl5n@`f8;6<SemzK&#|;s@QdLet!bq?kM;6%+Odo*Vze"
    b"A)5co{q_;Nw<Mq(-U&^s-(J~=$%Jid=L!3gggXHO4TMa@q};vO#d@qHVWv3rBwyp8+{xYDJr(Qvjv&wu7TQNW=;{)D-pNDAqX@OW"
    b"RHc3P%1^L<?k8Jq<#R93!Q5fA^1gmpwvV0`CW$b1c$SvD(&6Y%T$>#-ol!@q8r_0YFn7Rcy!NL*0=}Lw!i-6g5#k0R+6LUymUBz`"
    b"eb2>5PtZm<H0ar(Kcg;K-xw!@($%rOJ3a2hK!gh$gm$2)Von|?GPKteFp`n5R<B<_x8wWEOqu6KeFMEM^Hv^BY58V6(X2t<S=}2G"
    b"&|b;>vsO6##*lW-WgA1y9tlVM@XkJE0~22$rPqlfsH{iR>s4vne#H=>3YgV!Kn|#EH8IX>_qPO2wHu`(d$&#-z1EI1nzxB_p2+_0"
    b"(O#{R{H=nWJ@hqE@B6x3ZV6JZ-Z0+4n05sJM?$eOY>Xh%2YHvM-xqqvxL4W|=)m(l2@T%cw&DMC_*o0hv_)pzYz5|t`)O|^G58}4"
    b"PHIC#c)?9`&^-E<(Pd5q{Mki<w#BL48JQ#^lEX0#yy3uY&q(GtFcVt$3}>EM-FC+`S+{emTTK1k+`YzuSl5S|r@!OAj(p^fGHzP8"
    b"%|g3M-L*>o+qq(cvT$_y^5x6R(W?f9!K^*s9g+IdRh#Tq_^WH-%~G&#X<Zoa-#M707HROVb_qu97ZB8&_lHZ2v+#JyFa7ciJfmu!"
    b"M1?#jzwa7jxd{&BL`#9_4Vbgqwe!%_(fOyhpMQJ*g&&^lfxSAb*3RhVM67T9Hy*aDw(2JVY#`RJ1K8E(<^SE|C_Xe(f?;^Po4hQW"
    b"%Ezs+>#KiecVSfd3ddHd;_S9@G$TYKetncz7s?~M-4xM&E5RYIy9??j>SuFoZ%||%8zJC3wDzirbea0#TVJu*rp+m;$XwXhWC(WB"
    b"86RW|Q%0!z&mHj7Y1kS^goQTETj$8lP|VQA+QHK-1cq<KUHl@>_F#MPzfem91QY-O00;m803iSjWNE)43jhG*Bme*&0001VWpi|M"
    b"FK=^mV=*!^FK=^mV=*!^Ut@1`X>BfZc8wZqZ`(NXdw&Is0~%%5&DwIG$p(AdHtiPI7n<(j4nZKu5*-tjB`+x}@n!ShZ)W(G<hB74"
    b"ku$^LXgE(Qzx=|^KfU_T!*`<Kwc-!omb`AoQgC_9-h6uZaDFs>*vN-f-g0?w-IUvkvqq_6mZn+JD6wYAJqACb-fUY|RA1Al6DGOh"
    b"ZB|d%1^`)+Z_KFKwv&MRBAp*kFIn4dGI_NKF$h|z2|YU%Vm6X@f?sF6&KDI2igl^7T&{VksbC8v6SZn(CV5^?7{6(Q(X|vUk7zIE"
    b"GZaHF$;(nsSedtZIK0Ncy+yc&kP99PsM&ORCG6J0_*#!c9fX@p+D5M$?5GO!7BJZR5=f+(sGZ7+R#szFOP;AVZ?~XfH%upN)n%fl"
    b"2OgAprgkuoIq9?8<T9@+Uiky;;mvXN(H7pQ_}m;nJbgFm!b#bC@fp1m%(9yvVrmh)2vIG@^p`#-TSRk`e0lHigs|5_a#n1%M)f$N"
    b"wE<S~iWhCB3U<m8XE><oS$fG%Pgy!WSf#09m@6f&YI~Tl#4msF!0pthr9H=p17QrcwRWJs|9#%hBSy&$cUmC%m6h5Uw3UmdCypqv"
    b"M6Nas1Qj?u(ZsK0j1zYCsOmc3DfZ7~(<okEaUDz!*@9n*nkdL?mMpn%;!7WgKcR^1*Hbn-SWHj)6khDTBvy7LIOw54<UW|!CF2#4"
    b"e_tXq|Bg@=5R>8CoArl%DXr@dSNKDQb9EMqra4a!R@3P;olW`lFj|K{%SN(9)Gfc_k_kAg=?Of3Wsgp1CfLtxHe6+QHL>wRTppsv"
    b"F2qmI*w4r8*(D0=qpF8T+Pr6<I#w?DO-7Q)ycJE2)@c$C{v2U)5s5aK2|JPstV1N$OaQWJvLSHMG%cwD){-XD>0{8w^l;)iFSaW4"
    b"$t3YZV&IT4+9ha6F<8g`B*+Qlyith64|_~dO-V5B^B`rCc-F@)1APWwwy||u#K=nj4iZ<yisW>oQGR4-iHjbwB-~oXxG40ZktDxG"
    b"R(|YLW5kyXDe=QS3R0US1vO0LwFq}Q2%PZmAY+FNh5Rd1&9c4DB?rT?hmPP@thwyLfC-m%UO8~gX_<pr0_yQW>6X;%fJf25Hmc%$"
    b"lQl`Wx?E>D2-nn^(qfYmz>YPe5RLjIY#)KA$dyWFdeu1d#jfSL+)5seFxLle#qDo9c<FL+1zF<TqW4Gw@%Qs_uQJ`kW$+r`k;%W("
    b"h&X$Z#Y${+9{ui{+t<>@H^z+Qu-0$MzQs^ej`PYzEBRkrj$trjQ<rNU6dPLTrg`zz+944ino8goXc^k3_{tVdE=yC#!d^mwuq=m6"
    b"sCIR+l1(lC$EBh)(ynZw#7lPm@r_<}<ckJfF3KCM6n!lLb1Vc`Gx)_qG{d@a!aA6DG+*;v&FlamorUN@x~H_TeM!H9(EDS8GEK=z"
    b"h*~L&St*aWHBy0qtJxh=+|qEO3GV_*khwD?oyK<-Z&TinRYAA*g^dQxw&vwWHa6s4NZtkHksQ9ZHMJZy2DU+%PuR^4e*v%-s(?bU"
    b"!rv7C0J7Sy^P(xk68YjOa;XZ_QbEtLx)x=-3P=EHTRKGR&ZN_iQUjM*biz|qd7&X_XPQt~q%bO0d3_b_t=j-V-4MY}FKC-KuOhPN"
    b"hHS&7Xvz?!Z4*$~#ZW@BhGCS1=yk5X;uiGW4Fw>$ug?t1mdZE71pp1%z!bFtk4`^ITbY}h+I4bJn%&NxLx_uY<khBM{_bRSb&AU$"
    b"+12`-CSEUQ73^O$^-^4AZL?u!xL!kH{Ozht_~IQPBS~O9i4RkOt#%_eHV61F3>2JRj&cgpfvZXS5`|^V9$})AYb*=6rYdH?HyXQx"
    b"0A0B;uJtDrVp2p^tzR?mr*d*yds<CGQ(P3nQ;SIZn7PHwdpxnP4w=H-to4}Gq0#|v?r;(3n_bNLW``>yXi8w>i1EkM;w<E)DvwhY"
    b"(mO~>pfrNb2^LAyf$=8x>WYY0+Rq_6Cwde>cMiG>pk%IY6mqwbGSiOYlF}qVnfAoQ&e7Gf<h3Tz_8hGz+ins&k25(${-@CWWlPA_"
    b"Ew-?35P0#Ym+$`7lMW&8&wf9Tyj#1q@2@<E&p@X$D~8h9lS`z3<AJls$Il4%!ox6QAn1>C4O@{9{2OOo8Z!Um{J$Sw0@P$gO{GDd"
    b"2faEAO6u2dUyW4bs)2%OnQb?qGENLJt+NO0{)$+17)djcwYv>Zu%VqzFZcP`9xvPHV<R3GShlh2-l6&<jWpdPI!{HKcECW>4yHBT"
    b"S16&a(jA~vMwv7#xz#33m%Tm-EJ<R{$(B`qmDmhKwW+Oo4OiP|qFZSYxz)~1cac+4`bu0Pqu?m>wN3tsD+9<2n<WI_yy7wnvzwxB"
    b"L1JE&iOX$tE_BM2^%9r=h!4W^q7@x&fYVWLq!!t^YtKysCyg8t1gzn(J1((={zr0j_Wteb?CituFW#LcWV0Xse4o90`{68m@#pK;"
    b"XP?iL^ze{%qU6oMS6}}Aspqc*{`lt?3pT;bx-1%VYy+QliWz$B(2m5n?MU?PNJMrdVmlJfjzS|5fsu^ZSBah^A_EJ}L8H7ukdcYl"
    b"$i%?NR>;&GH+d&1BE1~svAwy^XTCjobMEtBFT;&yy^)-^KjRJZ-7wqfT*r=Ds6jS)i?<ZUHk11l-lEg278Yr7><I5i$Su}j-!8f$"
    b"w5R`ms6`Sqv1g`L$N8Jy{DqtM%v*P<80mB+-ivew7)3e*+ZXAmv<@R371=J*QLP<>CoI>4@Pu`GRKeiQcBYemP$TRH;6agai+Y;)"
    b"PT?+O3(ktFR;_Fny2GzpYoJ#30HLGkmw<dNmf1pLo#Btkz$ggBP+96I76Pc&9q>d1iJm@wV$aUNg9>-RJ-+!EScjonY@uT)nr+>B"
    b"Nv>s2Gyv#QJ%S8wiyUU3RM#@v&qil_m=4K)HiG_$;_gu;YQESmu>+!;+M_F8FRHIIhq#u!KCxFOpYYu19%LhKc*VfwR?yWi8>yjm"
    b"nR1}m$MaXL=`gbG=q|<HAF{V!o;;b&2UjK-A)-4I1YoC#&(1t;H%{wx(|Hp@sNvjw>#_txT>lcnY(3et<%B^yywi6L+5;zJT`WCr"
    b"=<lw78KO0R8+~Q`!Ec1-i=h7gcgIe{?-V~M`AKjS(x}n|!02XxP5@9vQ#JBra5jK}ZL;9&nCD}m2m#CCGH)A6?KD94w9!zF#vj1P"
    b"`s$HRb-ceG>#IkX5Buup$2t{$vz^{2Nc?qRUpqarI%uoo53N)Ep*1~NJ)izypB=S!qk5$#FAVmBQ11^j@k69`CXu*N98!MN$3k;K"
    b"M~bBcvHNyu7m?YK>)k%PbwXUEmv?s)7J+6%&=f%9t{8mJhd3BX_gk><aU7O<i_yMMd!As!<QE8q(1vjcodt*8v2>P9wYh8+D=MDX"
    b")sB^0De5b>sPg(N4SX1dinrZLURr(_i;vhxKuH~V6{|TfS=}(5Jek_97ft1_sW-A|8_)wQnl%Izp_=;0yS$bt(=q%s`1ce1wrXzW"
    b"keI%mf?IdFWFRKjUr%ZDE1REK7(MVasy=s69C4%s<Ia;nSWMNhCo~5yKP0#g8UU-GB#dr4VvvMUxlc@Wr4hZwZ{|w#0-3sxwD2dc"
    b"B8W4&olrnoYEJfx5EPYAnN+4VrI&*@2Hv+m*00nZuuVtUQq|HEYJO18fP8K?KqVyh-!rtRvnk4oZMfrh=&crh_5Ul~`#(@i0|XQR"
    b"000O8001EXIyUXCdjbFemj?g<9smFUbY*jNb1!dmb7L_wGB0m)b7L_wGGA?FZEtdUE@-V(YfsxS6#brGaR(A4D;cFw3DFQ~)1+w<"
    b"NNCffNeopcxdn^FMz#ZGz<-|~jpMWw?d4DQ^?jUk@3D7x;p^GQ@97CGkV#BGm&g>IQ4~k;>Fgxke>Y6INGqaHM4PvQT-5|PD=>;S"
    b"DJ!a`M97E`<RK3Xg;XVFDl}0pl|WL5HtmJ;0&jbccUUMc@+c}elM3gz0verbe>7DvtBAawUJ{9L48!?wG_-57-dEC}&UdulQ;@pL"
    b"x%aA@Pj|4+>ymRdC1oj4$`<6<<&1O(nnJ-T)?7TmV+4BX9vmGx&Y4MaI90jBKI!glgWKyJk0dv{$LHU1ykY#Fc~@=HP^GSk7No{z"
    b">>X7kW$aH2HapNTNv{}|P!oBh<Mzf0*cL3f^m5#hszH~$y`wXT+t%dA;WW3l+A5IsE(YNoQ#eS1QfAG#fY{@@d{C~W+huStfx*D+"
    b"lU|fr4&T$UM;zNq=Pi!355pw6NFd7~K7_aSm~_mZ0W0mcM9>SXPtThNou>YU+EScZZYrcv9QbS|QR&c*SOCBzn5={w9<d$r7Q}mv"
    b"VQniVhRGYNrE{0}VzsemscXUSog_u0Ka?7$C<GVr#y3V8Rg_ekbqOE7yg#*S+elVXtWHP+_jT8e!j5BkF#Qf$T!jW?a%e;~FR{{S"
    b"3=rR@;e5kfTi<J(o4udm!dzlu_S-+$cEA2>^xI;KWFhemwm{Vg<~rc+pWPF^<Ftf(K^4CAK6`I(>Ai+B33Zxva(H_36!Wzz{bQmQ"
    b"ZAkNPg>6v3D9Zn?|3GItFm^)B^FVL<CBSGrUJdO%4)aH@Ri@t!2JR<r2d#hUUr<W}1QY-O00;m803iUGBJCg43jhGk9{>Oz0001V"
    b"Wpi|MFK=^mV=*!^FL8BYY-whBUt@1`X>BfWd6ijRavQl3e&;C=JPmD%l4yIARV`B`OSI#}mQ<qFFI*OCI0K4U&))(VN-UQSkfY=T"
    b"dCy)f-3`niNzpc|Y=J<dyV2;MuR+fFZJ9B<lI%+6*VE|*(=w5vkt|xt=!;?DeW)^HS-xDVNQDVI9gapvVHvZxAFhu7`Qd_v#z<?1"
    b"obz5!rA4kS3-x^wY9p)ftI(_xwWz-SZt|=e=cc#RdCH2=A_?=;H}JJ0G3BDrc_fXgXEycF%CuOjMD`q;C{IDM6pK96amCC}I*LTC"
    b"rATE~R;wRj;v&zi&J(YTE;AA3Mx_<WKPI=60lU4vz8kRVuWxT|uP-Lksd)GC{QY#m7NtsJk>;^X2DH~iG7GiJ9XAt&+KN<ZS+RS2"
    b"emm{;dQk$VW1m2k3$%66R-}K{WAHIn7KV*k5OBJj<-?FJfDhQo<EzQ&=l*~N{QUE&xPAY2%0@rEJ}Ug$>&yOtc+{VOe^#-~naWsR"
    b"*rBJpxFjCaO%}DMPxov;&%z|X2kQgr$D4Paa<a?dD$iuU-=qDpTrwe4rmPTwk;&2@jgD6qQV0EEXMLD2jMQs60H28D_+6M7*>AQW"
    b"#abC<WekRy&ATg6p5$6ALM@g$OeIjDE?pYD{O)qCs25Fo3|IyvsKqA9!?>lkTGA5x%b4+4nIZ`{oaLG&G7H-J_1SpbOwwJpxZp=i"
    b"Tk5QyN}_lG5rGHuQtKtFYy!%BksDZS_|0}?&f97N!`aCkNVO`!&c=c(ng?Z90rBgzFpJ^e#(hQ4(D?&f!ddVyI*N(6RBj6!hD9N>"
    b"*fZ;pfpFAS8M1JfMa{<8yck0E2)cVE-1sv)v`lj=hec@vVBc~vx=(*^MUf8JgNp5Hz*bV-uPj(~Ej8SeDAc1&%pM<f48CJ)$G$r^"
    b"{tFu&ykgk2*HQNxY9+&1YV?L89jYvrkHLcfmW|%L`7Psp_LAhcW;&Z830d0gxx8er*b5f8Q?cV?HtNH7I%{WNqB7}3&K!#~&&e^M"
    b"4fC!fJPW3&uef)n&J@zl$&VB{RhZq&;ABAhA`N7WSN*4Lhxxh=lTr?CE*2XrP4H^K_(I*oNs$vRA~#H*Pwbbmm-~#T>}CQuQTrOY"
    b"*GiGFH-O*l@&8T=LB72nI-!<Jsbv;PffWx<5JT3FY_2y0CLaqJ$|{_~$d*t|!Dh}3ctV$NVs$T};KD(xEkn>HH9^a1F@#yeogLHO"
    b"{xFAd47gr^$wC9wL(4Gjs_*2^kbI85;VSbGOQ>*?1Gf!qZ&u;x%}=~PT**hjMiz17UgO=KtGB`*FjUJ;04Tr=SQG-1h=qKVQE9_P"
    b"BFE_G1NH*qROj~^$~w*X(^Ye5*J=o+36d~f#36ej&RlgN;=Htw34jzu4Qq3>)`sa9m=3V~XV#4GbSd#Fl(8cJ(ylEI#o&E>fj~QR"
    b"9R1`mTk_nPNL1KoNJLMZZViWcTLJiL2E~v6t|IQ8djUww#}k5{A*OT_1c)SnD+iZWacEVZ9j{MEqhkUcB3z#iks1sS7ZD39A8i0$"
    b"mB%W(AM?^KkN(E{eQ$q46reU=DxE&SIr$lLVBrGsg^Fs#hPthCI5`w73!0}u2}o*Kech_}j7Olo0iv%@xDx=CXaAK$A+aSc@vG}Q"
    b"ar^5Pe{u(guq7)xy=I=pymPgf2>2Zl#?k;N3c;P2v@9+?R12*vwNGbOZ?^s3UppAE1lWKg!LX1fy!$`EL3hlB@c=~Ix!IHnTCaha"
    b"LjZ8W49(JbEU0^wqV+0qIEKO>VG6<Vk%9jqYyt#|eVkbH`L;Rte`K~Ee|_;H2YK0A={$qoSCebJKmjfx&ZpDKow)pPi<bowT7KDo"
    b"`aTha<eje%07s+}>^J`T1T~Iv2xg(N)Oy@9#Psg+`q#Vf6akKkZoEvwdo$jK$W2`$_n2|gUqHqc)qO*%rZqk%UoL<G4(#q{=#mUv"
    b"sKo4Z^3-*Qssk9_Nrcy--dt9RASfUstH&|VWR3xR<WiH0NZBLj6}Z3a7R}9rGCTPT(@_iZyBjHsDr;ir5+G0TgT_&5gY(jE>BRVO"
    b"0Kb4-EKks#AORq@rs_u-WvbFLA)OguefGcqx}d=pjBmsA>f;%nHVjXFZaTma`ndxPv-}9LKQd^Br+d{jVP>dNSb<9`Lz7j`sy+k{"
    b"5Y#~X;7T7F6v_hXJ)pb_h#_3aq)*i_D^rQ7At0lH<o<5yuXBuN?6&WaAqTK}eLpCEFOjbwyBvI{fKa{N@&)az;lgx=2bm9u9l)Lw"
    b"adJZcI>+4=P!)d=P*sr`H?@WN+|}@%eO5!)<Wle!7;y?zd}o{}g)j2+T@75YR!E@^%If4ZH!*iTM3Mwf@{n*EpcU6#Bv5LDW(zbV"
    b"APU2{(Szo`nP+$et#Jre(4YgF6k?8$J2)P4Xe;J8G7jx-W+B=W;dBEcH~6+RQ%Kom>TM6Xz(~*~HUh+p2RON(;Pa=Q*ls%+R|um4"
    b"DnXymJCwE8z6PZ~LG~K3j~AB%c0Iksx)=d|hkM+UI`+C}<lhiLcJsK<CHVpGrQojJ_w}2`eVepWN$d()<7)%JEKH)FU|-vl<(42F"
    b"xl2vhLf9>u?T+Dl`0geNiUhn6L|TB}0XaNqz}UX+c#i2#gZm9-4+zE$ha@))yFz{aq-Ah&DxqX%S2uSA9*o&$66}EBUs;HhB#*xE"
    b"-Lz7*N41LEZyfc4d*`4Hl?UvG8?Us_4My2ES8y)3x4r_?raExjdqjCHT)Wq1v;W#aHo%6pk`HdJBiYS#g><8y5(kF;k0cJn6enBI"
    b")B$J!6$xUtE--RJ{ywJao669Xnz9wm!;}S3A}vguHp+p+5>%n5Q4xg&fT}GYt@F?u;Bn!gnSxG)g=-l>EoFWeOGEqTf3%WGvYnM="
    b"e2=v`4KuaGHg>#6XlH|asU263v@LL7;}_4f)j?J44>m}LlRT+q(-;`L;kxLa<RRC%sP7k8f>BEd6iVI#w+ULu%;?vEfdFD*!n8>0"
    b"rl)gEmkfhygGxbP0k(`*J|v0fPEy1#v@(OPV@XxrR^p#MBW^_9_c4Qca7(AB0D~Kd5MlEKsuR|kEi6#EV%-5cS8RH~8)#BE`d58O"
    b"e8FS<-T8-);`&y6xVpIhbn|g?H$jx>E*jkm_R<dLqw+D5g=N9@bfR^x2kbKf2|vCqGmHZN?O$@^N9}&49?}|Nd*Io4cy$hm%XA2A"
    b"sDQ*BxBKeYgaUgBTIL?-cl;Qk$DjX>Ac12{K=-P{0!8?cSe99YP>r5>Fhx@Kc5g~GXu_wRIx7<*h6#kbM7#y2yy|p^_^d_;>b1|-"
    b"07T(=j$3+kNS7rfpfEzCyIV)sZ0U>w+s^~2H-Avss}Xn3wUeQ$b9}pHZ0~Q}YF7EwoMe$(Ia9W>LZfl@Na89eB>_qiahVn-aO?-v"
    b"VPtkZ!sk-{Tek0QfJETK>;|hB_Qd<kc%cEo9h6bC!p)5>+dfF|WvA`Ovy(bCw{9=bk_}dc=WmN*Y}D)Z6#l@1FkJ|;n}C#}G9kEs"
    b"QNv&2v`fS^9-ixaXr(fHLn}cn4ft?@V#h+nc_c)?wR0H8P^$fwfLEO^7}9PEIra~8`1{?NYkqNvPgf>S))MjgN+!ja->58uqD4<r"
    b"YkZS(4-;T*en6Z<p+79_U7p~ZH$4z6a`<oe_e=NgbVzpnp!mb$ujE7ZG>5KEO$Te(9gul+)HuNrIswQI$&JPk9k~Wa*QMl@pj+oc"
    b"ri?K0Q37d&uxAC6?$_MIf+@Eh`P|0w=P&Td@yMSYj|+8O+Hf7}alj{+?<Z5t=bz56KD?Vu@2d9x8SYp!d54!f!FA!4t?~f7`*b<="
    b"mGENv`LNDVbib47=bOKtoQ&A*`?t(jzHRRAXEzc<e^8JK>W~f`5n%?5%<3!PhPtr&xo04jXHH4HG6`*^bAZGAQR1(}+c)7~dI5<^"
    b"Hr)WcPA8Ab2GujWlL^NEKTt~p1QY-O00;m803iVUgKn&*8UO&KOaK5H0001VWpi|MFK=^mV=*!^FLHHmUt@1`X>BfWd97UQcH2gh"
    b"{;#L#LCz$gL{cOrOSUG=Sx1%~?aG!{lAW2OXmLQGNx}jFE-t!^R`0SuH_wq5+pns-fd(&<eKI_WMKrprtE=nY)pQ)^tV~2+q`|c~"
    b"JwHDb{qA5Ojz{uN_(>>kqEM#d?BYZe=|mP&nTaw9@o$<)@mXe3>=$V!@?a{%GL~7_ah#2fXf{u?LipKa?q|8&7-#8B1Zf=0por2W"
    b"7rMh?S|)|eO#dLiF<+;CK8>T18X2Kak*0AqZjz<td~|O*f63Ftd{1*VX6_dRz>N5aN7E&f)weR4S5PpaysI9{(L757ndeo@ef71F"
    b"v-voR^}32^Ce1XnG)apziGmIF4ik70Xz7j8wD16NRCPT&J-uiH7eDj}RxS%erWuGPF~ZM6(>atu8cNRx`EI0ln`WUNn#r-uWD-a("
    b"juMSf9{5?|&7!QD>*v>J=WX%J(eb-qFz3hPzaO1=AJOvb@tccZ+9FTO3=lFur_I>-<>>5444GuE$H;kJtDDI@jc=se>JoZMv2p(C"
    b"=Z|Nnhezk<-rJMc@6Iu#rds##?CAByk@w-$`}O$4o6}!KG{)X^6CcDH4uz8xj*xLKMQ;O??b3F2qa?>hyFFl3WG<nh=Mvk(VNUcS"
    b"@XI9g3yGx{vD0eRbY>pzgL(C$=b2<eq92CM%OY=!8*uD6QiC@(&JVqxPfmXZ;?6kq{r&yDFxcyj_I6}28t?UX_Q(AfdxQO*o!v0l"
    b"ACLE6?(I1nr{`~~QG2}?FZcKN(Rpt-*zLb~wG;IAcl+UBBnN@?cVGI0eSh%km9z2o^ut9ptRIH{&S1B{Ki+-0_iFFe_@)2y)hG-H"
    b"dwc!fZa4-WdprC4p|f#zbpGk&!h3ssbn=D>>^d27iZ_-;Fm>9(3Ff62+y~$vdQvpX<Rqe<^lmdq4!;1AK)56Xk^G{}J>ng_*bs{!"
    b"huFv)mE&<^yk<Pm(}xhp-aNX)=Fyv~DVvNulG>F}7v^7q(tz5gH`potB`u5k+h8SBFpd`#Sxo(6FfaAQK6~>ZzV_zW>NND`dG)rq"
    b"nR}sM_zQ1W0H&U~KbwQB)RSe4$#BzOMT16jk|zI@Sz5hb0sa;}JsJD+9GnPhv^F+2LOEvcWPR#E3Cy5=-PQpQpJAl~Y(E4@CN~i%"
    b"*M%~6oexK+q_e&E=l?h#c%)GPiw3L^Hqzz{=b*wUgHker&aYb4E37)kEA9c|EAwo76eZi#+?99IsXA6T+r5LV*xTg+)$4i$aD$TM"
    b"8M;x<`o(Pt0HD^YfBov9LBY(Apfuj%&4;vj3;PisWm%fJW9K8G3^1P#&o1_ME#nmBVix6jluWekdLTp}oqDyIEXphqm!x(GuU6Ya"
    b"#0L+gd35Ktu6RI@CgW&QW-?r{BcG4Xj!#}+oSv~bR*P3tnQ3YWS40h_f8ExysKOeO4O2It$5CN-vzUfe+9*y(F6q&>kau%fTJ%x0"
    b"Bc=zgtYg_~jP4=VZpA9v*mm=&-v=QHka&n?;?ls@<8M6&izEXCjJ6nBt2>o<VKk9>fwsR4s~Iik;*I+3$E7qo^eHjjw8Nnck9c6r"
    b"h+7|<l%lEhGL1GLLu<HdTpMOFFQUXJpF%G+gQ3jA9II{8#f+%*a7z)CB->D865r3KH1tw!^ccM3haogBEC+QIQ6gkg&LkNiS5I|$"
    b"(CJ@UOsa{^B<_-N0;OCUec3;_>MBF-I({BR5t%PbDpaq7{uL2)<QzD}&DAzgV}FO5=<%}0y<S$&JN(>R(l*5ZNx_KdZRhU&gPkjI"
    b"=qQ>v3|X&}y65Fg&-hm{c(J!q{;X|vj*}ZdjzU3RNk_xM4zn`}V<~9IELl@j?)vjNl)pk|mq<t)<+duGq;;#Vj2{po+zidBe+dYg"
    b";yw_or#}6+Z=EN2&}P8~f;8Wxm})#NzUs0O^a^<g>HaNox?j?$#%xPa8w8HT0}5tnHr8-0m~alK*^lA7kzeGFN-z^!>~_suv@xDc"
    b"{1LULbK);d4JAaF>kZIqvoC%e+WqOV|AJ^!jpKe`Ro7uH^sCc)iXvwFUgHnO7MY*qF#ehn>39r(gFFv=&hJIXdTez^QQ;{9Vm~^f"
    b"&qMR*pHeh%<$eMA{I%}kUIyWQTMXJ_m#u-G`LC)68f*lx=dKG<{K#*4&K5nXLC+|m9Gn9OQC4dv$U;HRMepvxn(5%~QTPQl>diXn"
    b"y}UD83VYcl??1!8!8K_P-dJU_{rsB9#z?v^#iqivCJ&kDYRAY(|7tNVL1xBtjbLu+wY3>eTe!>{;-{Y!aP<=4zvr2kOk2-ZtHgwC"
    b"2-ZNapj5bP@S3Zm0*>mA7sSxvmAA>PU1?$6M*EMsf@w6*FP-BH8s}VftM|&F7RuK!jciFN3h3Rvc%?Ohe-kZt>2sGrcOk`!J|7U7"
    b"8Uiz9n1A9gYOe{bJG<NiMBJk_?^I*H2jG5BnO_=6F9-#|;zxc#4b*XL)AqqpWPzbBvNU!M7$7@|5qqDkg}oPeftIFs=&;WSiq2&b"
    b"5nrIwL+?Ofo&5unjGY6q`^al2{9BKDKj1-wRlVCN3Da9QMBo>|>9}trW-t6WZz>SgcCg4G71?g1Vk&ANb?D`@uyhfmJFPBQH*phr"
    b"OD1dRz=rra1#Qxw)sR*AKvaeWa<laI(jjRfr~9hK))j3e_W;>_69vT?SQ08-!D%g-GF}3MsRYNlV$tE5l#AQD8w`5AfYf3&tLAbC"
    b"7O#(u{!w+>3F;|8!Hl%r%)fIL+T>h}{W30wJyP=n2mwdS_^aY*d@+HvQg=l<r?o2jUfPk_mC{d}VrL&gWy2NZiQ7DweL;oDj|y7F"
    b"erBJeSs9b-0S`PV3uP|Gh;63qFSdn>;PnGr8jBeeGHo#f>ySTlV=T*e;{5cTP+^!DNo?{Y2b+juDg`{>qVxLAp#Vt=^dSrguHqz6"
    b"9RGnWCK?dg=LGv#a-IijgMnOp{<z=k4Z7m>=e{U&@B}6t(9Y9a<qC!w5X!ohUezi?54Cm1C2NNMF18+jdjlfdjKz7#p;(nyP$*p-"
    b"i}RDC^FeR#P+YL_=tG`9b6)FbaLjEKg5eL9xC#!hmEBdiP$-D07c|)lv>Lq?jyq$<QN1C%>g)8^&}6<`<L>6*G+TKw>)8z}#8R^Z"
    b"IVsoyBb3f<!yhS&ap$FyPjsq<Q?U@+9=L%%r4!ig!Y(wmoI_33yYAc%%!@Lihp>+9*pV8Fnmcv+CclJF3xv}=WdFT8le2o1&KNb*"
    b"M<01D9FW!ES}HMAbG&Y-sG^@0r?)h#uh1jQ9~x#!Ppe%M2qNZeB{EI(Jn+mCh7Y`uIyQWScKMo_$dMdgWThlju|-3B(Z?T;xH&D0"
    b"mF+UihS<fgnkax0CG<h9Nj_Xm*43)7$nKjSJ}G7s?HCLcP6tc#&iw3JW^J+QXDlK#PDiTC`kUmG`?I8~)RwahlRlL|gfI*4Kcl(Z"
    b"$b?~M{W)2cHszRewe9H1gl(;|9D=xCyHteaavvEt@jE&Ge56c@k%?t5qCs!v(`Ry)!oHJtb<YOH#&h*RmFr>Zk$|Of+=vovh;3TN"
    b"YB1JTMLKGMxBH->KO#)|nsH-j_vwngTcpn0v)Avxi9D=k+hQuC$rR*Bq3mP-UT4X^j!;aVapupY+f;<}Ox{HDwmYBCoK_>l(SCZ~"
    b"ucxHb`xg`N{rlt7HO#*l9qLe`L7_{;@2k;S3?DI)2T;6E9uYt6t{J?f4D1j5(wKPqD}!1>dqp(661=<%<h&4W9jUd&87w5+MSf!Y"
    b"g-+{{GX`_)9De+ya1jsu=do?#yoU;z$Hj;ajyAwQI&0zA>O;+>BLCH^p-+=55EJBb1y`8Q2uypuW=Cqj;S%z^ehF|hw}v{nT>OL)"
    b"`S2P0r`koSqO3loq{pEi0`LD>(P5xEAWGW(Ce_3I@+cn6<PZS!^(P=Yc&Qz=Kd+neHA?519HjD}DA&N}2H*i@zhFz|WYO!X#u2>S"
    b"ctJLr#&P8yKhFi)?H*QLZ+#d~VtjG}`n^UzRGG!L9@JJ$-&RI4=ahzP^Gg>SF@qLtnZSMKUrR3?eZl&3S1r1V*m(jtzitL4i%1gd"
    b"b+eIE&Jnaqfv^PZAbxN!|Lcd}vfq-ct>3z7>j$`+8jP8OjxXuNkX*0W)z$~SMqk)=wZ)fo1kAD8330B;P(x?4&oQizP&wH=*zM_b"
    b"$~C>bbm$9ZwK|6mL$zEmY8}(N&*ZB02LlA**yHZ(+PTufz<)?N7w<lN67K=#hn%Df?kqf>nP2EITKGYR@nVX|2N(xFTuBuQ$m9kn"
    b"JZx^(Nq<asa_GH2IYFfE96FD+t4{jj8Gqc6s^OOt4ONztHT6RF)f%GZ%(eW)7?H>zm@y^Q=(VS=>P&%incT6pQlZ(?8R@hAcHTmF"
    b"04luu<M-r`-*q-CEXni!<NrX+!>uiWAfP^tX`H(7GBuA_!Fau*tW0Vi3Z^o+u6<{c4-3J{LAHjUU%WZ}bg|Z5Hc|#AYd`BRFRyzC"
    b">po6y5a9T9)*d3RCD|%+UiBaUYshD>c^>;oGt!|YUTzXw6aRL??7o90X7LWQC#5ac#01a80c#0DtUSd3?TQ4H_~^B3IqcYS*m`cF"
    b"uZ=ad>S1Tb(nLfQtwot*`B`bCKnM0Z7f1T31~)3BnEd9Nd|w=+U@GeISEZyn`F#=$l`7LJ!Qw-PX2(Ss?U}@oEeVB$YHZksD4+6a"
    b"U=ux?QQ(#^1SKHEA8v1(&)75(T92A}S{!Q|N~uVDVeG0y<=)aL^2IH-RSASzEkU=l7UFd-0$hs3nK<7lb`_UB7p^|TK7^$Py`T;m"
    b"_iirbwQFrxYoX5ym-coF^aZJs)sDlGRpzK{wUeT<cIf_u=gfYHT^&QU0^vvXq+AnY(-+v#{*ay1DI2x&1x~a-isP%Eob6xT^E*L#"
    b"SCJ-g?rCFV3471yqMA%(D=EOsiztpct4l}el)58sdYUFCm$aTX6{70P<$?O!&BzIHM{JZ}ocdR5Ay`~cQD}<~5G&tg)v!d~k~wGF"
    b"NI4JwLZ?uxyd?3x5iUBxF(UsIW7B~yh9EwL0Uqc2;Fl(8SttCD>&OS}o(OjI{9WapQ6heQY{3U^`YeEw44{h{50}YSL2E(Ku?RsC"
    b"KPoWmF{95jdhdZjJ#IfRs9No{^&Fd`-|LC(Z8g<;q}IFre;N@WuzubK<XxDT*I6))Zv2T9@R0xbJyaY>?m!&LBwrKTG(_a-+zEZ2"
    b"iV&ZO*;hstGkATyZvRDFJZ<*Z2#yZcEp>LG03Y4W;RuE6vEfX8?cO5_G&4WFkxTlsIiaym@Z(y7>jA5@x%sRN;51529sjh(GJUTj"
    b"*1Rg_;puh6Q_j`#l~&|B=-I3zo*~=i>PXHsujYb^&-xVBz`>5jQJ`2@QibCmzf;{=#c!(0C8v5_Q%F<9b}bAZD-2bK|IY6zcQY?_"
    b"jU=D4)-|aMy;b=U`j}=)zeV%yJn+=3`kPmz^KO2lGAfid*Tp_dW9i*QCY07lv*yzx3_gS*pKsfO$k7e=XqNmaG}=N}dA2G<^x1E-"
    b"cMY#COo^u{1_@$AWGXe$2J3RCf6%)U>QvNIC6#o(+jh*>nz_2F<iUcYig~`ZPDN+2EI4|TzZ3si!ta49p?usNn}{GIf+dfFsDR^#"
    b";Ka}KXp#UL44fa|`uDl`H+QquwaVlYDMO4DH+~lJ;f*1fE`d=g)oM|c-GSY;m({MRlgY^w6w->NQPX8@XkGM6C4|A$&pZe<6$m-)"
    b"iUFFZNrpX5Dt$#MCHJ7<fE@KAb4d$AeZxBQQLQRVp+b|sDJWonl+MRGr#qrE^P%U5R26gsMfv9QiFa}Q{>VE#{cv&g_X|hw#Jj^o"
    b"Q-Rpu69G0t&aesiTPC`MnyTNzg9A!4!H=pAOu15vEYqOZHD{Obv8eW*Rf{?~O=QGX_}ov7;W(EWHK$gLO^J<YrhsSI5c1{B$tr0o"
    b"vo812=^V0;?T~?dPz!z(9pE>dB<0pte_wRQN!p2v)VW%bOjxBOIrvxyc??KHzXUjn%TC^yK92R~s<D|}c}Hc!gli`VR5(W!sBPXB"
    b"`m+Tcj3sWpJNj^Rc6{iay?(zcLc#|_5n4`4*lHTsf7$DG2EG11L#duH;nvN12+&C#Y)Bb1j7F+SVfQ|aGJJDuP91%5T6Usp4QM-h"
    b"{S{OnLs;T9h-_M0xeng313%a$4Nq859Xytn`Au9*KfHbx#Z8xMRjFLlhQaPLHF7aWWlH`8kmcHa7hg?q)M{%(^en=pz3jE}r2?Zo"
    b"pf}R&zRUG2&jDI}8v!_N$McytE8{}h|33q*dADKPj|<9IWd4ln&qw9h8_B7E6Q$WV%tGL&VeCN*#NITVMcc(J%snX8Bw2y3O(8pn"
    b"`fU?7#|HCxW3ZNQ3XX=NAtbAuqQ$x`r4)4eD5Q-6SU&cj%D(C;zBb2dQkP$oW;K1kKGSNy|Ci@P8_Cb7obRv6?KMNOZ#@D~mI)4e"
    b"MyHD^W_A~o_@wgJl6j$XeF=g*Y6W@KeS-CO32LuM@h5N%%K(-;Nv&fezYq@!`a<2hYShsI-%Sc6TB5XBxfNxzTj+o%s<du$&lG0T"
    b">9-v_jKI}X^494N8!?4P%9D!cT)GHCBE@&+woU0u7UjW>$HThw`&;9LL0^*?QuCz~r*Qo%TFy)7$~9Q(1#*o{TX^I|+1JM03e{G9"
    b"2x2bEbuT2{$pTH@n3cLv@#E-j=&*Y4I820LMF_1NRfZCS>rLb8A9HJkUbSecW1ok4{I(1FJIw(N9~KMiQZX05vCbpv`ky8EX04M^"
    b"-h^%qYRsY9?Zb|hM|TTlVe2dWn#Fz3WmMM+vs(Fcb%6|C6*6)>$i+Bd_y?7)qRWh&?>2<w+l@Iig#@ePAMOQKDCb_7@~Iwr#JV(6"
    b"U6iSAcp+pbmwox&fM1&O-@Zp>wLI$*EbAUvk1}<GC5X%S&$uHM`SzCYOsLNyjFmUzR$#y8uANw$Qd$J?<aM%&BuVO#dq8e{Rs9H`"
    b"k=j&UPF?J~hDwX*tQz#xqMZ+?;`|>U4jt|GF)PGD*wvS6F8kWj=l8Qw8ds@>=AG4MDGxg*%?_&KSZSZhh}O$DRF-bUy7Z4OS>KG5"
    b"KN+?8T1xZc4nhE#H*;HD^G40oQ={AEdX?PVNr8styFoB$F_otf5`7-%(IC8TsX6s~G*G*~s_X)FeSd5O+A$>VXb(}Ps0vt4=1VpF"
    b"G!!q*0rm+9NP!&&L3KnieIFqXzgD3phe}lDqpEkQ+9{_ORHd3GI-<|u5>VR1=lXmIDXbzRb=je8FkKdI9bC1Dqv*S`@H!jeDU_-@"
    b"=Vf93=_k=25P$9VUcFFZzRwqehSjMG9p@1PsY)7CZAvX#v(Q&debA#@ZP#MG8PTGW0N6k%$%L*>RRb*L!S!lbquyd(<HFLYOM^sw"
    b"Gm&MDA!_qRS2+2E$fm>M#m-9TIX_Z$UMLRNb>Zao7_gh7??E%s|Lk0v_PQdRp-R5!JQNSrS{<T<bD)*EV~n?#PyNA*J-UqmIgMrr"
    b"fDvwt(@O`Aw0U`D4`7uJVP<`facXC3!{gAV7VF_!FsY#EhUljq1fAwFD(%4Xa%%7m=c1m*x~hl<V`Uq+5luPxUu=a~5zd+dtJ8=t"
    b"D6V!@Tb*VInWF;TjNNvaY0;n!xTCfd4eE;p->Q?d%{+Cr9`*fUpdVp8Gb-N=F+6LN9F3Y4(M5kFWbOMObiLx>*()IyRDGMLx;4&j"
    b"J3y?t<)i6kLs(GSS|@86Qx~YATLID*z4hbiCOK(947j`;JKsI9dOYau{r%C=O7d#0+Pqp1mrFoB9>kIjPW4#QF_A6tHf^X#U#*AG"
    b"U(h@?pGcCEAcYR)<+8Y{1`K22xA{Vqt9o3@nrpbKur;@9@GAwU%H-BU@W|Ju%5($D6uEv2NZxh$aEO|zmWi^C{39S+>L)<{CNzW6"
    b"WezcqlKgJ~HltG&!5o5T<Fl9}-I2s5NlIOB>ziNJeEjnk9$!5q@?p-m;7iHBD3B9Tl+{opl-t?#6jWG9KmFmf>`R)|(hbYm96mVf"
    b"M=E;_5lajQtL|&+jDQ`zsbO{WW}WH$xsa`nZf4i`?&{kSI(&zsp`S3g9x@@mF^bYbUWcjDLG;#fR>V$qRADkNOQ%+K*ki4cQ}NVY"
    b"T{N+R8f}37g)we@GxXk+R<1i6qjF|zyC1G$N?0*m11c*7#?O>N63}Zl3+puVqs1!}ca`~6T`92HgDY(m<V(e@S4x})U>UsfJW5b_"
    b"9{VGnH}j!pJYDL|KZld4l5GCoeVt9<mnOwWegn4_VN^6HbcP<hpTP54*2u0OhMup7xQ^L2aCC7$m&1>~s&$X&L+9uYt5SzYH~gDE"
    b"oGKz}GE>3Ok*CEno|hw)&^Bk)D<?BsxoWc0@i+=1=mMUq<CmfM`S=65PXB&<_!Q8JD^@}MAa5-mWFI}9<SJgGnvW;Z?R2W&MPa~P"
    b"I<Md!a&`Eq4B@nO#T#|cPwecfE9AsDd?BhW$|R0v5z&b+K|MJeJ6@EKOCw-5bSqa>8F>0*ypdLYxsYEy372PX3&o;C*m~$xaBWGA"
    b"YB|T+NNH_RU8$RtbY~B6N<Q@y7uQ1h15ZzQlXsLnHYjJ-1#y{3m#;!v%jmDqNX%s6-}u?k;oFku71p26%@yxV#_CWFQOhsqlvU$3"
    b"+$Z=`L_uY7G}`*Ak;b0?5dPNhS<q8g?S8}PnE<!1JZrimYImiZ^y&@$Zz&ozlT;_OhOfk|%*n>#zv31?GL0pmG)Z6o8bPn3biqF?"
    b"!Lu2mt$$HTUFql=0b6=e+l}f?W2wX<R)UNQAgIYxTd#f%DfY`GnAYWhD))JQ4=pe|f{W{_4lXo#TWm7I?FMxqeLdZx^frI3vwkMf"
    b"SpZA+a}BtiT|?`q;r>5RO9KQH000080000X05S!qDEJ2e0A&#X03-ka0CZ(@baO9nb8}-cGBPi6b#7m2Vr6(=VsCGBUvP47Vr4FH"
    b"d7W76bK*D>|IS~b(|s6w2OOI`fb8)hn~)jyHX$3BnYzp6T(T^KHh!%old!4z->+MK07+)1>Zl6XQmfzn>sBbG=UI}oLJ++YB#R=+"
    b"C5y>45KrWG@f%@jXm+keHk;4SiA=R9@<PBjVVXp;P?~(0Urq_*TqxyGN;@5y<XNE!E0(}oiB42x3CWpW#WEoE<_)|ygqdod3ei55"
    b"X})P*)G8KF?MoTtMTXLv6)loHlCkJ?K2B~YWNesQzK?6ZZ##uhS-cjO?Vzct?%d913m`-4dP&`R_nrCd)9v}hKc8J)O&4<@c<vDR"
    b"P=}rpDu%8bxufGyh?CLr5jz}4C&&H34MKMaE8ekSf#<r6cB?}&Kak)?|4+41cz!VAZpa3%=bf-a=DB<T-$#7p0T(g!7!MC4K4PP{"
    b"&YLG>!lR?3J`V<ia5NeY-Eb(}eiRPGP#hl(25dAOje?;U9>2+?kczK+VX#C_UW5j)6Yu1ZbLI|5$A?k>WZ-#G0IULUbmFnW(IKky"
    b"wbSW@B7)$s(D+mdZI!vwu#niNMiPf-Ewj{*VzyM^x^0x4^V`YUV&Y%V{4dk%i`f?<BM7;ZvP6*an9x*HB4Q<oYgk2DVUndw#8WP~"
    b"7NO6xB#|1jkL-uYkq~-i)jCv%;}CLlOd9>jfnnAX)U5Ut<SW4+{H)Y@sjWM@l$v%4?VZCnFtIA0HY^ol-7_hT`yVG~7xcc{a{l2*"
    b"izhu^6s734?lRsQ?>o<SK&Z?uyX73pDB9N;s^hzg;t8|WOS2w`?QIwSETzz`{$}aNRu~VBFBwGX2g<jMAjq|^|2BRVNeD4&1eK}F"
    b"BIQ{qPWLn@n1p=z%;Hi^iXsEk=%=({Qo)nT%7P29n`wbq^jum0l~yWX#_y-Wenobghyamgh>-%fSC5Y7F-6#bd`FTx6l#+K7AlE+"
    b"aoJIMEVV^h*p>xRGV#}<ka4yI-+K0)dtaS3+TzJVIFU?47ROdW|GRV6{F497-;?>j=8MUd|9Nsd{cZMv+?*{w5(_qLjB}$z7dc&3"
    b"nt`ulky^D7oBV?ux#;71;jZW1V-za;5W|;+iJ7C;bnEz6PJiX|-_cK7HyDLM^V;QqC%>1h(4`_Z;3_CR{=k;-z)GDZAd`dL8;5*G"
    b"7cmVgrb2{@go4Mc(n;040s%lEuwBF=0faW2B+0@Oyai1OLf*jtN+iy%mmLMm)`QrLW0nLVBM3F8B+ayWazq-cM+q&0`uW2WonSW>"
    b"ETGwiA}E(6VG6n&XbwuOL>vP8Fs|iVAPnghm=DDm2#0)9Rri!3bfAih0)1sFVkFID#<8^;nl*?9qc6@cr<XI+UD2=a6v-Y_vJ@$}"
    b"g%i%8+{o?OmGdHX?y$&Bi^E(6alTO%5+}-x6_^MutQI=<AxjH(fcyTsk0dYa+~6*<txEt;+XjLSAJD%RU!`$Xuco-V%}(7Ncr{40"
    b"jiHOvLGlPoT>{lmWAxrhQw?wQlx@SV!V-v-uaFpL0>nNaA>Bf?O(zF$=q!uXK`OFLDejw2=bK|rzIklI%kvVrnB_YfXCN7=y?)<^"
    b"9eQsy3fI(#d3grq0*8RW2reP8u?2nJcU`wjEcXe1;nh3o+HEavPu@|)r&7_X{(gZ@_|Kc!^m_5C>~4{B(xTnXMz0{<MY@DMf&gWC"
    b"4n<hk1ZI*My0(H&$@7lXcR`%-2Y_4frpnTH_YEo*Eb*26OKjb6`33EVWb^0Ke@|!?=C<mAY@>y;(EOl;zQdBc(}u~tP2RuQe@G#b"
    b"cPR`zthIJXa~1;2mKB=|S%8$R*jO-8M)GM)>-hB$r+T1Q4^o;zu_w97At%cL<>(W@punaf)8&|!I_eE8I_ThAw<->JV$#M;gTQ0k"
    b"o1j%G+-Ybafy|N<$dv9=IgbSl8UDVRX2;%}DX^BILVq%&YTX%N$PwvU767zMNN;KY{cJJ2#kRX{AP}<CbYae`ZY-We^$?UY4(Xe%"
    b"nZAdTgUopUVR8*j&oO}CpzQsD-1>&)7nlYjrdeDGfUN3OfQs)go5Q#G^{zr$)Dy>!1GC@{Y7CiDNQ)gv*#Z&lzs2&W8V)L!Exw^T"
    b"L6&L1!daf@)V|+_cYheFL(r`!m1@dTI)s!M!=HH;MKRtvHeX!KJ}tTg%MQuBp=<9HW#WfrlJ6%;0L%M1@^U77?UaMhuN-UF<C@8$"
    b">ba3;e|r@B|1CS*F${WG2{*iPYhg9!RQbI(z15UE)7$=xh65braJt02m!@Y(Kt$FhfsKtrq-7$&VqyIS(`?0UJJZ{ySutcE-0$&y"
    b"WA<zBqX(o0#$O=eNg`E(o(Ay4@uyYD{#wD(&-Dcr?zPZf6nSnb?oNj-CgLZDMUAj~HlM$74Q|AOAXO&cM!T<Ix72VH-oi>pqX;o-"
    b"{!CuB--tdVFBmj(^|digrjQUNH?t7Y+3qFVV39++X7a-5+t7T$jlPfF+V@T0_x*&))c5NaW9}<>BWkYW&RMZ6aiY30J60$lVP%f;"
    b"#=akB9InheCmkG7S$)K!O^*g8^d=YM8*@{G0Vy9-^Dlz6=k)u{bdIQ)3bh^D%b=d%=yzl^efUioO>m5y9xK7m(`y`df1RFxk7+fL"
    b"zv6c-9<j9;kJiWG42~u>7xROBn(}A{9b9s@(~f!Fjy&cS=bq0008mQ<1QY-O00;m803iURNd{F`1pokU3jhEc0001VWpi|MFK=^m"
    b"V=*!^FLPsIa&%v9X>w&QaCv=JZExE+4E~;9L1?&x-8x>HzMxk$2XtMx78rWPQuH=#g`n6<qRqApNqJkZ|NThWj^pBb1`<mm^^m6c"
    b"kYbEotxIhjxVeN>I%#rMDC<-LpFh4EL!vWnU?Pl#g_S8xHeU0u@%R!B;^7c39u8n4i)0=%#(F)Kdo*EYCGL^UJh97WI2U%FsYx^a"
    b"VRg})8l6Ka90{Nn+~Ks>`}^ko{dEM_S2rK8?<2Uo`EvD%-;H4eho?so3{UXy;N+Me5B}&~T;AV2T=6dv)T6K4Q4LeiDm276K0ydX"
    b"I2;aeFg)sAj~ms8G5>UPdqtLprxBd?-d%jANibM{@J|HQXfUABV9>15s9K|Uqc<2ddd=FvKVh%eOXU=-UYJC3BP<?4u(VuHr&hY~"
    b"tOxk0DHPhl0M19SmBBf9Un>=Qj8Im>gUA;0${1||_ArK8IbT=@Q{`Z#+*}o)3kjJjBn$m^EAldv7C&&ZaZ(r~HbEs3iBn5S0><JW"
    b"S`~qrO=71xDcayL0ya@I7Q!9`yU~WXZy}RKKyeF0m|_~?MnKbk#bc8LwMj%mgyslC*l!H)?}&p6xxdwGhh7p^u#-#_KRdXU)C<Xx"
    b"4Y^@NF_S@+3t<~XpYaq3?;J+HNhS*Z27|tx@4v_=nPK$3?JXD?Terq4H(Fct%*oao{v1J*d>!$U#KETd1~j_Hk8TqLeruw#SF<D}"
    b"tZn+%`#P9!;8G*Wta1|Urbs|puoBPQA;Z&!QN;|F(qIt~nOBJ69!c+38dNGp_5#dG<htLh7p`15i}aUZq!Spy6r6_C&`DC^K&!5Q"
    b"@%|EWoysikAk{e-%e9k58dL}I?Qm~>hQIy8$M8S3MOl(|Kyf5?gzyj0<op~C{CMfd!#X$6t%WJ-)TlASs7|(;jMA4xo+~4R6#o*Z"
    b"%_f4EtlWy?{3nhBjDjqj9o?ISj1UCNDAzwn9|Yz_hh<Sqs@Hh$)m!8678tq1iF;+4voKy6JieNQZN9O)lkdgTE+?MhsgtJ9-;3e#"
    b"@%MtoShevGf*r2ybu-$-R<2Ohc*P$ZV|7P|G@e7iRxE--u82G%hGTC86KceSO_ahqA#9x|Ef4&+7z_s@RUc-8N+<F(tlE-5%Oi%K"
    b"hc7nPTl6Xjm{YmrrA5ok@Wm;;XZ3qhzY|Jnjxev{*dS0;zm6~>P0NXz)BC0#cgFh%o!PK6JA8!SF$+6++j*!ysJ1>}i=dL(rsYxi"
    b"S|-HQIJarwkTU_T#OWe0ZSb@;$yCbDfE7|}Ym+{mSD)H>e|bQ$&_>NvK^hnoBq(y8mMaf<DUH%8h4ZY9Lkn$WDTV83bxTnve9UPl"
    b"GG2ci?c%-x)th#3X}MCE8j+Jm)Bo9)A-q&;EVwA!E|FMSH9^N$Ds^*|b=rSxpi!GkHJiIuZ)>LFBe!!gJU&5reQAlSh3x^wbGc5{"
    b"Oj;L&JMg}8acxqBz<}faZ&UW>X-SRwY;f}BnfZhF^QIv_?(DY-a*595R-0U8>K9f~yp4e<QpofS?`D_dueX;TL;x0PHL2<^RZdf2"
    b"(e`(@B^GO4R~S~oKSyXU#VR!#677jhyA)lxY5$bbodo+H=LH6zb1JKh^Bk)==d2>FzuXaFn~Pq2VP=aQf$zK|NTp4TDxK2Bi1Sn@"
    b"oQFF*W09s@)LR0!&2IF@ZAv+!%U=X@nUy1UD_3>FXe%!JAFzIZY5P@1G;pfG<VfaPCDM*|TXBSU-l<q*ZgdbqjvZ?$u*CSB9oIGx"
    b"m|Adc%D>2%t*=MBy@HnGordA(J2m}ZP)h>@6aWAK2mk;8ApqvPjVEsg005K~001KZ004Alb98erZ*y~FF)}hQbY*jNUt@1=aA9&~"
    b"Ut(`za%3)Wd9_$ebK5o$zUx<DaH0~L6%|X9$&62KdhVoYFSZ5)5s-wKuK=JWO~(Jdy8vIJ9+s0<wjKnqi*I*7?k-3v{cE4wjkGEu"
    b"E48zgmWHefO<;^9yu<;L6j{kNw}lRgk?yA?D_vw{S#T|gd{#o{iHs<vqmjzWLR*rU=jP{zn@y^g&E+>!<Rd3ua*GqBp7;|k{e+cS"
    b"xl*ZYX1+@N=6e6T(lP-c`$k!nD{G~(BQNNoO6GwzQ2b!n&YFF;EK-)Lyf<i{%X&n}q!5zv#Hwe>wuKg>(MZS@DXY{-ri-l!j9TYB"
    b"4M{1rDnv-OO4to5t8yC>FFO7-BJe_Ys$9q&d=ky`wG7;{dKzEGa=>|4FMC&OZKwB2rh)`+6@;MPy58jED)PQT)U1xlO)KH8*=l7a"
    b"tAiY1EJA{|)ws6GZd`<-qLg_+w=^WV+@g!_C>;}S0JfGq>&$Q(HP`{ckNid8*Ng{i>e*r&1k|cbveJNh>cQf#R6fg;j?c<L1R%6h"
    b"1P(Epl%(7ka_`N#cR^Law68!86Erl5@baFUCN}5?BkkX1U}U=LMMN}218a`i7j(E#F5*Jmr;_JY8MJ~?;ztHcbx~lXk?Xy+InU%^"
    b"p{MX&PwF>9-CzXnrR`$iZ&u{6@ZnvLpA_l5L8r!($s{Bn;T^~DF&T%gX!kl2eMZsg#L31p{G6feqQj^%47A_;{a|y<5osz@kHCq~"
    b";XOSM-~^0T$pMymi{-6qglw>Um^EPHzD2Fqo#c7zY$nWGEj#aQRQ6^IFRMFk=}&0W>!o3d+2_f%M0yP#P)l&jlk~}HbcWuZ3PdI?"
    b"$CVI<AJi0;P9*(A=mx^Gg>;QMqD+=dL-8@H$Z;-?KH_i&$r~^Eb4)Klq&)dvfvg2-rUXiurWW4RweSXV_f1#+ZcMU~8NaAi<&g2J"
    b"Oy(9fV$NxlA-0v$8Nz2tSuwNW)7jiXrI7UJx0m!nmQ?wg*&>xtLlVfCWd@?)Ix59lvI@qu<tn#(Or|(<L0jWSwuO>YY`w&T4=ubF"
    b"=v}pgn?}nL9AdqP<IC=J<<cc?)FxD7BP_~Ka&LmmR2eX>OI}?r>fLqiJu^lYzVuU4m2$-DNK-;R032U+C5NnVUreaAvK;z=B6(^S"
    b"p267#?l@?`8_SpJd0(E>sqB0ne*hP+m4Twh5Mm0lKTi7o<*XiCfEC6GLJhR6cat&SNq9_nyZIGGWy{L4a=2pl@^V;k+xFm~3L)W)"
    b"t3udc^osl8vZR2?2-`h6_Jx~Sxw8R|M54+{Y@?cxVGTzWSdlaSRJU+WVMtuSJ<#!|O9-7%c$CWDlN4MW93{%ch5kT4q{}8FjmM``"
    b"(gUscY{;+xzST``<cE4_BIthvTkath1mkhEkvrfWq=leoFs2C)h9zz1!jQm>=YnO*WZWj3VUyxfb<Ua%+Y)0SCm^qby36eX)OS*N"
    b"Xy5pu$u@3Rx)}PQ+i~7a!O5XYt*@HbZ*>arAHZfAczv%x@dBT}S3GS6K(|(jp^JxJkb5+Tak$Scrwa`7AP8E1gO-eKbpd;J*?J?B"
    b"CsSoE8f}$eg@z20zcnfyjZReq<Pu%_)Y35>d-0yZU$`>Te35Ip3;yA0B|mG8r!#7xkF3uxf;8%B4;;RJAwXAP=L77o-#T>iv*tE&"
    b"`Clxon+}JtjX8Zg$fnjd=jmSqdq~&1-NSfmM@|8GPUXm8IJUYGUrQY0%}J{E@1f(PZ!p<G8FQ8Pjbc+LHl6kOf3?rNCV~$ZilM(w"
    b"ZMKA3>;ESGjI@#(A508SQSHRxNva#}6)U<6_aSsAp_qgs4#o5_pM-G;W`(nO3g2^lKSGJ?PGt3SlfkZt)C|sUe&x}AhkM~Z@nrhp"
    b"Xrm!v{bP;Si&L}h`O4I}<S?oCADslPzrx0lYqGm%Oq;ERS~)GAu?Ca!@s#5*%mJT*7^!%4A3)0kL4rih^ZYE`|0_c1a2+l&HpqfW"
    b"IC;$Du)es42mtmP8g#qd-Xi19?Q-Dqs4C%02I!DOBHX=|1g{+L8kct`lGH5kZZB}BdBXNf#A(O@m99*s!B*Blmgr#AW&KqJ8Q(F9"
    b">Bd<B*irBy271B&^twia=O<LmB0Rj~N4&rXQ))#R!v{Q!kvpg*40;)rGe$iz+ecG43b)?BP)h>@6aWAK2mk;8AplR!2ZWmj006iX"
    b"001Na004Alb98erZ*y~FF)}hQbY*jNUvqSCV{2b#X>x6MVRB_IaCxm*TT|mU6n@XI(CEpY3Em{Il<rJA<q}%jE-(qS4@|02Y$Z{#"
    b"Ew3aK(qG?mWIM49gfQLA5U_P_`t+TPpp=fqLJMQ0N(o<ZnHo#%QV_dRM9t?ilsqOklgT+bk2#2iq#q0h2Rx4mJPK<9N@=GflT2w#"
    b"l<Ca1N=U}-GL|z^zP^RWN<`;rwyqwG)p=+O9lOqisWc|=I~LbG5hmlIsO0lhS}TmLp8o|WozB_l`utZiEKCRR&CtIG#y#}xF*cX6"
    b"V9XC-rz(CDo*!gfi`1Hj!IXR=)G8I5PpMGKn2>2{!Y4KpX}Aos^@{p_=X5d|-A%xUGJ!~+q*iIL5Z0sDqZ>qr^#=pygxJN^nEIWw"
    b"t80*^&R&IBFq0|m{C0Kza^)Wx0*alVs|^O`QD*mP3@76izPp4@ge9-~BUZUX+Z-5rB0P-<8ZHkCf(r2n$;7Jg@lxt!1sL3cGvjUC"
    b";^R3t!vE4C@QK8nfbM<f84=IRm-xX)=Va&(w~WyTEMenKDU9HS6oAm#c!(8`oP(|-PR)%LHrFX}2mC-$jv;Qi`7q1r)I<3$u`&^w"
    b"nUKd~csTI4mT^x^MsU&+7TKJKR_QgH0}e|D_%JQtHLyZ}SX!_VGNHX&@oY7y!ZylCKsFPhtp~$o!WV*0H%f&Qz^F@PI#;Yft2E_R"
    b"00JdpQ?oTh>H*K1$^c!dT!7e6hF5PWyJb9dZAag79(%P=HimbISK&TTo@LA|`QY<0oo*v(zTexBixchqaCCUw+o}P0us5f?VFE(4"
    b"!!W40JkQ}^W3S&OUhla#=zZ?>PI_J6f1t*4n>%OpY&<&s{r2YS`i{P1(O8k0F6r$d=J_C3y8N-%W?Z5oIhP_TIKfuZF4+^0WyC@q"
    b"8W!?2RhEfo5$0C3$>wwb5QK|s&DZa7#VI@-^rz(SA?a^pcWj127d`^Ft@7wkSF~G5cgbMTb=5O~hz<u{VdHau@MT&j(oPefdnd2h"
    b"_%b-2?&9Jr8H5ypTz2|CE?MYF(yra{-9pi*9UNj=H#+9h2m?(_JXfZx(l*jsX=fwLXE782OzpBpiZ~Xu20DJ;&+RhA)@kSIW2#mu"
    b"OA@JEQCUIoVsp%n3~L7UxmkbO=l*^g%yI(~NJ04PBZ!Q#p<VJkwhj)Y(Sb_ibsGUN8@S->=|qkiDe-Z4ZnxxoGT!BG(Chcl3t!JY"
    b"{2X4K{2!;-S;_eH>uWx7|DJQxKY}mtx`VHEg*qg2VZ-I{PUoU11$_+q__9ronNs)#1t3(Zh51To<4BV7C%NEO6fGzbX$}%e0!yaN"
    b"3~X|E@*7HYH=Wh5wMv|bQ0!sLA=gf^QhI#`;o*-@=1M!0P|pj~wVnk_&<z1ZTr5pC0jvRpoA(Ow2Rbjaj`bNN4Q^XR_2$shz2vcZ"
    b"Rk^>1@|C$(=~jCd!$2ckGdC*Tp;w$}rN*Hoqc{u}VdQ?n>A0TZ(PHGCuL3vj5&~6^0!5Dw2ED;CAqm&t4Bb`cO6(qbU>BRVK)cn;"
    b"{`TdbCbU>c=sVi9&D0h?(oxF>TBAjS1CL_eC4dUD!1HK=+y4{hD1|RnW&`RYN*7S}aA~qm!|HVd`^LwEy9SPPsBxMC_6uTA@sHcf"
    b"!rTZZxJ<MR`n%~@R>L5}OAIg|0qS@VzTYH4B?fcgqt{$2`99oWa?%3iJCU!EEiT`o8^|ZIugY6=1%ALt!hsN2B|TX5cN?s*SaQP_"
    b"ITk5pB5!}dcHz`gb8D|&YTmj>-Hj%9?3ep1WJKe_Q!O}t-aV3HN^m{B91k`%cack$sTEuaipd`6P}E!i91^SCbR<m{m(x{^WH702"
    b"=lnCg141y<8U$9ao0J5NAkQMG<=$@KQINSyOjYmP9d(nPts_8js}>8my1L!$VI60cf>rO-z*0EK!tES;@-F8qt!CwTF9+PV3xHgo"
    b"dwU<-*nq{12ce^eg=-J>f#X`bxtlg>Gu^`)GQey7OTk;o2+R**y^HnEtdk)WIv*X(U?Y$8<t}z4#cr@pz6(-rS&K9RW<Oyy-VsCU"
    b"wF-9Esk^!pL&tDg*L%BCpn;po1-ZB<msjJjf1Qp;r3vRbfT=BU$Ahm-sD(&j;LR`{0l?zOUPfQ!W08M=%|1-{085)nFK=@#@nQto"
    b"l{Wil;MSHC6j808O6Ya*D>Wkm6tr4nne50pVK5RVf-y2263SQtvm#@(P}@{cd<zQy0Z>Z=1QY-O00;m803iTn24pwN1ONa+4gdf-"
    b"0001VWpi|MFLr5UWp7_;Zggd5a$$63WM6W0Y%gJKbaQ!bV{&0_Uu<b^Wny(^Ut(owVRmV6axQarrC0rL;x-umoxj4c=?WUOg!WEb"
    b"+i2q`t*UVp0i9Nzs>mS@wQ8Kyaf&$gkKb$O`vVSXQL8xi<Hzr}U(U|ZVs`UyZ$eju2c&oJ5H6`piMT{}vq|s#wBPeYk6}qf<LnGA"
    b"$BSj}VLEy0BAdM6cj^hu*bc2c9!P;HCk`6zR?OqT^$)^K20OkIc!M^cL)fY2c%cD;zv;sg-E&FUNr2u7cRYatx(VSd>T$%VEwI>i"
    b"5$29Ub5A0Nyn~#8TJxUgx|(ef`o1S*faD9TNN@EDTRA~?=(<Gc-D<@+9Sl(Lf*o($+u-0;FZh@dDG9<t;9a2U<^(%uTR~xV<uOJB"
    b"kR|A<mDyy1Kt&z^Z5M5b#DT;%WmN7o+3oCZh=dnP%Gbb1w8U>AX3Ct7CVvb_s<9{NnsUsPjflY3#;wsFxnLAm!`^|&(Tk^z1{gDB"
    b"ByZkd+6@GckKuzzrMTk=5(E}rF=5$eYx*!9x4L^kf~*y0G<g{PZB$U;&ef|$IJOzFDEC8YVMRFqHk=#-wvPjY=?<eQn2tNdv7$Jz"
    b"T)d%d2VzG7haljpDl&g#$(>KkR%WdVh=-f4CmgVrdC~vlOE;UaqlpsU^TB1x7nTZZvvu=0oLIAm`Le<cN`cq#VK*e8!)_1`WSJBm"
    b"E8zMSobPRkutMJoIptJR2%I0pF<ZC8$)bApmO2vB0yH-U-So>=Uv)^p4K89FpkQ2!vUiezTNP`ggQD2f!2s)!8sF1Xd&Xt|ISbbA"
    b"UZh<_+7+aZrG7Vh8}-YCCji2YbTmju=X=gi<cwUo4`k;+Rr$7paM&BYtIH}tKsfcP3Lk3?1&1-kQTVQMrPlAJ!zxHPkv#exFGnd@"
    b"r}<l=b_{_KEUEogOEOSPWVHfOWf(L%R~nMr9rNpK``*9IGO=eom%+s_uxynGSFv7_tW}AKKEa!q>6k>5`|0@W<1I3i_(i6P1{dhl"
    b"r!4f<lrd0K+3{*lr9RAR%G#%pxN1j|yNau>Y-&tg-VQR?mC@4X`s$enRgAG1S;P5!_>@>9QU3R;?t{;VRo}1P*QeQVvDjw<yM#IR"
    b"go1uYZEv@89ybgn&t89Z(8tFCDwL->AJkJlPUqvh`^9oRAK&~$G*m9;1z8|T;-J>m8#*oM6jC<oqIR>Lg!RWq>QtpeQhrf0i}#Xd"
    b"X(pu@9R;vAyY$pjE*we>#oMo$zy8Y5LW9vvueO||NvUd@MtO7nMb=DivQEh`>iN|LpRl&kZ9VcJ>I|VH9Zr^ur|D=u{H7XJm#)J|"
    b"{#IO$)B~MGI)<*RP0julz0QnqMNRsf(TNKceKt?}+2*VqnYmf0h$%|Z>j4f_`>N`xT0^R_1R)W$j?j6kMmOYP05Vga>u9$E`(Siv"
    b"QF9b&RW;8~oQP^X8s+w<Ev9OSp&vedk40cxXm`<HZQldrI=MQ__EdqUZzbie;tizzr|&T}YNk%?9N`SzT=xR%kdj|iHsn2`&Tpp`"
    b"3(iTd@QyCt`Z_Hh82Kh`CZ4a&=)x|$pjLllpZ-QgfBP6cl|TQFnub<0x}EDnJ&U<(Gwq753J?guYcn#+&&t)GS!abVbKK9>3{h|R"
    b"kA8zR{sT};0|XQR000O8001EXDf5{8KMDW<q!$1HDgXcgbY*jNb1!yjWMyw(X>N37XL4b5Wn^D+bZjqjb#7mCbZ=v8F)}hPaCx0r"
    b"ZF8eI68`RAq2sP<@Qy<Ozd^S6kV!l<sm)C0;>_G##aWe*gv|s43nGaxmH&P%2{2Ba-0k@T2BB_sx1R2Pgkcz$Rf@!lqc~+e=Wt2I"
    b"0ZlS`i|%5^GbDH^5LuEqg?~AbKM*R=#e9B(?i|Z?(dE^-Wf(@U7q9cIfXT%&Cq>Dd=M^beNgOthS=oz<Y>jdv<S?p-zrkZOrD$bA"
    b"l0UQ$RhSnU<z?B72)@pvIN`nC=h@{91xkyFu^hv=Zxy`Ek~?npEwBhY>q)cm$;Fp1XIC)W;GS(qwm)W^PyF$S483SFc0)U4wg)55"
    b"n3K@4ZDRE1R~IM0;Sc8*ALbzV*hBC$#9cnMZ5M+-sess7cg7JiY<J>NK8<`goDep2Id>;hJDNlxbw?A=i6TC6Y-eN)w3d>RlxFE2"
    b"F9a{Nis_I~#?E-+v2e)UDFrj>)Z?IX!XlsZkVS+{hSNrc+Nvc_wX{F7CliMcU6+T>*oi_mp)R$_*tbJMDV=cQ+OFd?(n*~1u!^wA"
    b"^4bIHMv>>ZV`n%WjaX!l$1V+BZ|HF9`_oYvhCbs{{!D=u9{Zln8KWem)b%5qkLbt)TWADIm_4)!jmXIJTj6|-*Ht2LnP>$L9nx_$"
    b"WX!ewDV?|xb!?CF$;b;wt~2Ff=nZ{m=)F+jJ&duhb#M}S{)CO0=d);HgTWqQ_K4WN9Wl82Y&y27(*`gh0!yUx0>>#$D#lB#2*Nf3"
    b"95^GN*rDqX*CP&@Oo`8jwhPe>J&#XA5`v<q-nY-k^O?kl=?u`=9w5LDTzr3kTzNNC7vJyqdOgM?1X~_QF=x0CiCN{PC^%X7kCaI;"
    b"1d5tLbchTXG1RLlD^N<-d;qzab1FE4>_r`fS}`O>Y1W$Lj}bwnT~h0z5|+t97!Eh!w%KndhDjFUn8DmSZLM-e95XWH3-p-q)RemV"
    b"PYc_yIN+8+cA@ubfxflk4=i3n96K80s8#xxptX2wnsS!JB}YF<Qt??)WCg7ED2;qN+Pc`OIG<vHv^~w+rvX}K0zK9%JsEoaf{Ut1"
    b"Wi0E66Gn1@?+cRWyl4U>_=AwaQ8feto$@RzODcB-tIWax@LQ|AGwPs80aH02r^~>oM0DWQE7BE7ApmWSQ0O{5MBmQ7ex04RPB<<y"
    b"N3I{*(X=mN_HqWeY1ZYbU!zp%vR36LrT9K(Q0Y4N{Q<Jn6IACIN?zw4R@jO5|D|KFNR3@B&5e~*Ya)SwB?!!+`;OUCQ#(u;gIIS*"
    b"3TQLtu3HazR^rSoALPVM{jiY_P{gGjkO)}_U>m&f=6@G`-G>KEMS;uJnv}Q7*3I()eXD(Rw2yCuL^LsU-i10E0<UGVXvy03r#7FV"
    b"1+21S0Eo>KLirk+l}zdyPA?N0vPz=RqFI#+Q%m<{f;s;+vyRtcysWaStbrIq?^+f_#93OKafBZAO_N8REK#f0R+@XP-bp+;xz4;a"
    b"E7l~5|IM+idQfk(0;gPH#%V(I>ZMs`RY7^}=3mi|W+ob2_Rs~bKOx&oRHZqgw@?%A<AS4(21Lp-UZ&EH(n9CiJuhlilDUZc48fAJ"
    b"qyR8Vxgru7DtRu&WjXz$itk7wV-F2k#Hoss)>&FgQ+Kfd6~^zTvSD#OJhB%z$ef?!>+_QvJiof^FRmBty&Ue#>hf;!c>Vh#y?MWQ"
    b">i_yTqpdsxr1ns1;}%dHD6rc#AhgE9`E`+MBhbQyd5ht%#sKM94N#PjWf_3%m+$9SXXj^MXL<_&AzCqj!rg-61t5%BQ(+aeOExM_"
    b"rH~X*QWM$SWjIPffEtpbAe(L!O5?R1hagMVrOIfW=9MUA`vH%#Ow?Np?v^4Jl~S}@GhebI(@>!fqZkMmGzS?3qu|T#NWW83_Oi2D"
    b"$+dfA-=OmoJU{;O?R++Gb-jGif1awk^_p421^}n~zRc4dM_y*D-mAS0_>Eqok^A?G6hgv~Ql10&Nh&FG5>se`iVm}?APKr7MNGnk"
    b"TidMZC@Cbg0rUuj0P<mzHL&ZX1ncR_LRXL?B)KP>QZ`q53*!Rz8p;E}!s=EY?M_{LAP#@J@a(Z$Mp5^CV~0D)Aru6A0I{=N8{t1w"
    b"XIc%W#ALfK_XTXA-k93crrx!C4z*(MmepBs4IRhSN*foRg9Pye;sbE#H|y^Bqkj$Dp7Fa@DTMtM>UvWrVZmuu0Ku$MlV<BRNx^|6"
    b"TMm$j*F3A5M7)p1N{(9@oB<(6jF%27$7L}H4Cs4(g&W09J1|$zI)0`)x>-N7xLsNDL?!!NAWEuo)uD`a6u0L+YsdalFt9w(!s?M1"
    b"MbMc&zdF76e%1OIG`?C|v7{hPctCH%u~lF&i;EowzL%qK50={K7HS}%{VpLxAva3k$agUmAZy8mY5bU7o}C|GU0lj?(+U~=wqmD%"
    b"n0EZFqTOmjby!dgkXq+rQ-`<q#aiFO)zrt|GPo)#b!>=BfwSA-BLNWV`FR0}4ti^M!9dCNJD>y18@elKb}FehR3ia1JEv;dk6<&^"
    b"Lj5hYnuEG^#pTJJ6q{2hM--ggn9wJp_#tR$_kmi(aoqzAvIvrncVi*5sy^xKcU$1p#9sDNozQP^`R792w10L?crDv&l+@h~R(-SO"
    b"wIa=q1?c*hcC#V62M3fI>YqPweG^u3!qn|gd3Dw8Kho?V0veih2z2KMVhOOuiY%292M!Sjt}V~H$avpAft&B|UR5Bn`~c``l_(Ya"
    b"gQ#rz^nE_Vl5~9d{xNX$(0umo`11H_hEL7`J@deMb(t@KO-W^-S~eS&g+C1mwSzMQ%7uCZHS!e&Cm+v`Kh4#ur@*{E|Leo$*(p#j"
    b"{N?zcf$O1z)337&g-!)z0M&j|<TCYc!`i=Wx9`>2@~l{YRFYQfsDRvI`!zzc{X`ua-&7){Nh0Jq1t<(|zQu%mMegFP&<b{D%VOWo"
    b"V--o%=Q@k#xzWGr)X);FP^@xq2av@<YEuZaU;v`%j_jS@t99%)T3sh1W6RBz1{4uUZ-&fAEd(4Fh&4x#+oj&MOTBwCUe<}N;rh(3"
    b")O0!pkt8TUQlK4$JfW3P^kJLwfS|)4uRykyl$|wSky5o*{oQ8QPcRd7Zmo|DH61^yzax9do>bJH+5R%<iVJKFh0Tlr`AW+{mBvt%"
    b"waO=*@hm3GGy|SMjhnhv`}S^x+E~;#vX(R}2gu&LU22J-V?5gS!l2nRwOjl4rrr}<kw3ktqAxDAQ5eElvJs3GPs4ak;uPbWps7#6"
    b"vLZL1g{|XaS;-UHH}wWiJ0&gRT#}*yW0p~j`yEM(FosDjVj4{c1|!8L=Yebk1GM5v9vCMpPH&;lqbx#eQv6YR<3kAo-LQ-|wAS0a"
    b"Pw7{Fk66>I6l@@ia=^L@yM_>mH^(5*sTzS^Mg7Tjnon%Hk<T|k*VeNKU<eW+^1ZcXA?mTABK_Wf08mQ<1QY-O00;m803iTpT>OaG"
    b"0RRAq0{{Ra0001VWpi|MFLr5UWp7_{bZjqdaBW|0b!>EBZEs{{Y%X(leUf2o+b|G@zx!9b_4Xmz>?S5#Nz-|Zts?}IE|3NWqZHY`"
    b"B%-n;BpDOvkDna7B+I%Pgt<H2d#@gDFu-bg`!k;NoTR0AR*-aj!^uoAUC!gt<uFzz7R-?e1_Ruab+M9S4_jrH94bo%vOV06;A#bJ"
    b"R8i%QD~TVg)i;!ta9j&7h}tl%$=J(AXeJ#Atf%oX8D5Prz}0y4;d&Usu}l!g6G&!^s=azAX<^7QF0ojB^%|v5`inxBkIf9c=>^ct"
    b"u#&vhL%QaL+p%;U9iuG$coOOKIy!ICT$A9E(&Vp_A#KQdKCF3O8m{kFv+3RU+pv{%drfILUoIXO>-l|`+;QpBFbw)VE_LOQ3za`b"
    b"XoFuzmvJ%~KA>QZF+caboE^*AOEb%biM-wu$q4ok*sAo+s&Y-;(Dp<@w+i0BXVt$6P;*142Hu|!>!>4bUEy6j{-$xq9cKa=ZMh5p"
    b"zCrI49WGKNcz%8bT2nf5^LKoE^BsNSGhQ{-$J>pcFM3H7R?=2lE93lfc;4`<Kq72jMY0IMM9uaVUwT^k<=j#Wz5j>bhF)XQcK?e5"
    b"$U~+o|2HdF(itV}VO+-(pVAjx|00Tba`MQB&Z<A{8VA1tP)h>@6aWAK2mk;8ApnEZH&LQP0RXe~0{|TW004AvZ)|ffZe?$8b8}-~"
    b"a%pp8c3)y;ZewUJaCvv!z3X-w$+9r`-%nBB?$rh??jQ-v#_MpCge@cllHInBcdY^nC>to60ttEV-fJFW9%9aG%z2Y}l8H-ZRn`q~"
    b"_dc_}HFVpCs=P!-Mn*<NMnwLiWnN{pp*^w|lQV6z9%m}}<i#)AwQ1k<`wh*3H#0Lcwq~aGXsy;8W2UW5XRQs)#c--6>(+X_S!}gJ"
    b"wxZ=Usxr1#^Cx2k<qO&EHkHNJZ13rKW;j!5HLG=3=A&gkX~trt&CSKe(eVA{P5(~o+%#KP{j|2Q*V@X2KHci}X1(03vC&?;-^hH_"
    b"md0vrL5ax*!D@8xslC?Kx#nz^OMA6`0|T5dXXe_}&bt@2T&>y2T{b&y&75y$#@ezM+V#zywp`hd*2o-XmC?`bg*~>0Q_EawOMA1@"
    b"K3R*A{p4uL?DF|3rTstu$N#C#jDfu}*0u$}b?>jb*231z?ef3>Yh}Tp*2c`l7F*l@{;%PNI-A-nN1Iubg{hrs-RJcbo|UvC?e4p^"
    b"SVKpfh4uT!#JXwCF&2(yEgWbDKs7fjY^z}oEp3s&;dX0%C~s>2{a@}_Xt4kNf5B)+8xL(XoI<ux)D{-h;8`#x0NdaG_BT0P`s<NO"
    b"F>-TqK(Am#rX0{Kf@rlFQh##%tLN;C7Z)pgvj8MQ3C$h@>TqVbMd#Vc{tka>##$>EUk~!*(_+4GS{c8tn6FO;r^eu<G#;P6eqAb?"
    b"qmz8`<hXQl_F}o2Edc;M57hO=T-lkG<qV(kN2_<E_db@2ttx<Gs!uxfB>SRokJmK#nYH+CuFf=jk%75fYQ0)V%Wn&L_++#2rB*sW"
    b"&jOLIHA5TN#%cs)Px!P~gr67I90^I|L2HJi>8nTnAzw`aoil47-ico?#w&Xc6Ed5bge#azE<G|~hDBNW{^CXNqYhx{^;*BBRV8%t"
    b"X}|r2pVrF!uzz#kYqa#nO{deogExsoF`9UR7}7hn{s(GsEIu#lH?>|<@Ahua+gI3E0*OJdx9`sHuYc3Kjk;dYD~T89pF(BeQ9&;h"
    b"_1b+iK>)Y<tvmf=t8sVJgF@=Sj-ba%{>6(IBXg{MvxfR`H7uMYN5<MnoxRZD1K94FW5gE_QKQkmyGsKtS!)e}e4`N`8cxmOcV{!#"
    b"Hje3NTN`MO-)C{Iu$8qjn3>gwuk>SVue3)b$d$2}n91VtiRcSI!|J2^9SiDS!HQChizbKf-W5`RhcT4%70nuJ!<PlkoH+mzyl@Ls"
    b"?^$EHG#8`fFh$Q{pjF1U2a_=aB7p92_zFZT>}UloR#JbbrXKL;->G=&W%2l!hqW@-o7Dn~3w*+&Tms&7+i`|EAUA|oW0bKMvuEvn"
    b"8~FNW;FxR8hQC*jfNEICt!}x|Djerp-A2D~0=(CJ1a4#yOP$%q$b`i}jon>+gjN5HSVvatPRDQsU1#VgwD@GLr$FcfYn^bk+6*|G"
    b"q4jUhkzYI56ty%pk<^F4e9f`7)hq{Uz`}vDYZD-y8*6B8ge%2f8n|W#&#?ROzJLthftO>;oQ<5U94Gw?bAv@Jhj`~=Xc98gR6C^s"
    b"^6@P&rMFdWW-b_0_@nZwkS~_$FK<Rxh6PjH1IF`sZfs`jWP&hg{lM9SX|YC$l<XB-dN`|m)&5si8(_Kr%*+20`&*nW4470i2Z(o&"
    b"w{8|<4>M&KL*TFLDr^*4<SjZ4h`@iSoE3^+(}|h2Ue8PqAQ~tRjcVeTlf6S*nL`_xAlL8@kzYA-ZLN)oQ~k#u^d0y;kW{r$bSYd}"
    b"Ow^XLpa3#1e{`a~^X9<6;-aAgzPlJ2$RCgprzTRSfKGsv#<{7wJUY8sERErJ9Wj<nyuEBE(nJjmfL9YJWwowKuvAcKt`#sdR21n5"
    b"dc#2?9u9#WAs*ls>0ss2W;wHPC|F+^f<UrlAtP(JPC|()4ozU00N`=rUn$@Cod@{qYc=T=@?NX;kMNZw6n=qp>#YcYQNZ$$DSUlM"
    b"AecnjmC!3}ir*FYk=Gg?!<IbZ#f&Y@Ee8cnSjr2K7aF~WKn6-3xD!<Ud&R?9ruY^4u***^WPjl`ktv=jO9FwDE$)NSWoiH#aUlT_"
    b"GTODdrTOraGg1QaoWrR>4ts8{4TLulphccvcS7Blv=vlogjDX#o6WB(NC*y<%>o%Y$dHqR1Tdn5mYD>KS^@4ohq>|i5K-FdInWSq"
    b"N!;ZM7N4~g9cD*BD<d<RFr1-fDQ%eBp}AaZ_X`W(H>p%>wE~&|o)0e%fph_KU9I0}w-rQcBzi#u%r!ykOOwc3rO7L%()2IvJp-3h"
    b"l4uAdk`NnV0x6R!iKn<N(nH#^BIi1W;EmP9T<5qg&@)Ji3G?>goMSg%C3M7s0FFZOD8DVDaF{0+5+nlH1ZeNUML_FeYHpK>eE3s<"
    b"|9qqn4LbuZb_B8Ohe0<+qZRDNRS5$_JqHDY$yB^Q6aTtH5W`!H?J99O*fn6aRjFrE)<9GM6(Yk>3~f+9tcAIHLmC?jCZOjf(moo|"
    b"2vt>=iKRi$0hzDriRD>-!mqP{pOG~IWh$8pHUv{OSsC-Wxni;@q|zf$S%+rTBPd-wp&x0vJ&J#W4WfcKSy}7nY63L3ej-ggt(y2X"
    b"U*0BumAolf3kvDRY+^&j>Aac%_LwQ0<l6O4rr*56-P$KFd*ZSx8i$a?z#}E<VoMNnBZlQ7k!CT38c`??wOnZzZimZ_PNj6f?8+c6"
    b"e{O&*ot8SQKCo@?X`s5XSx-S31qE~ctb@2@ffOi<{=NZ$MfuIJE|G;fC|2=fDbEngB1qCmheDWUex*Akt?CPF0CKoK1aa2_su9wp"
    b"5Ex3uGzh9&oh=j9q9;On!gotipEYhY!;PX+X&UpiHZUBP!#fr{f?~r*GP^k0;ZO+PjpyOa25tYN=8^-7%!W37UfO^U2Y#U3)&2-e"
    b"bZyN*JO^qRnJ7g-*C0>};am)Tf-)x60f~g{F(8EJV2RCynFU|sN*kK1HDMIFvH_gpN$b_m|Afe$M*)<Dr?-AN!~OB@KpDItCqvBD"
    b"3Wf?G=eTvh)XJ!KJf`r9In;2oa_kjzE%68jUPYLV)yjBIa`mSvshw2#t!T>w?YsG0WpRT`<Z{4*-@Vh4<yT35^0JUhrCt_}Jspo8"
    b"A5}e_5%(W{2+d_dY0^nzPNv?4`oqrvXy&`7{Q~23jaxKtFkvf`S+msO8~~mtU(TZ1E20F(oH{DL^N4ugt{cX^pqH672Yt`m-k*RA"
    b"R`Wg$ducls8ID}tpd64#04hL&_EJk0-oBN^17&36|Ewkt!#${XZ}G9)UZ}b7q`;uEz@1PA$G);_TL_m$PpI^<5q^v4Ow)G841)J{"
    b"*t|fVG)KB5M(!^oh%d<Ce4mv$hkXx3MYpo}H^YtWtn3W!rCCi}e(v7fUAFq|z79(oO-J3U)?G`7g$(;p95+r0eu#UJU>-o3i?KD)"
    b"nSUf*rkF-+qqBy8V9zvZ1CifV?GO0HN95Pf$em!zn;{Pe>O_%ZhAf8LeWQ(RP!3qi8Uuy(YMmTRoe8{lxkUT1!g#3Tw<HjGoxd%4"
    b"zX^c11$uyGkGx{9loIc7HMj%XDH}Bi37ZugU13j_{8XrSeg+gaNJ-;Qj8O_-?=Va$wkQKcxu3H|F`!j<oDYPOvt5Ys0H=o@EaCa3"
    b"0kE~pJTAMB1~Ys3y~<rbP_0*9S7+SLQ6Z%~{OTLOi!f^F>`*J2AP{(kQgMDSWAn`_j}_-uYJq6H#vOI5{W?ngO7DFPfX64+3~00N"
    b"V!`#Z+W1$CJJKqE3o-<(@cCx0({ra<IPn(Dl}%Ox10`U`#B+p4f-6HbCMl0BZm>JsGt#c%FWAMfm=GV%X*g`R!fkwR8qQ`##(Lo0"
    b"X>YCJGt!?xrqEcv)fP}!8ttGqo|eG!lxi|)@nbCQ_$+iNpwG>@y?U0578hXe?n*<^ZlCzzp~^2qlu(B7kcYp@`PV0GM^I7twkQP)"
    b"Z%Mx^9w=SFq&t8<nDWR4Ep|??;kU}d@q@9i8@CN@ZQGhNh0XhaN3MYsy;+j<J4`>O&IH9L{Y&ugk3JLi9H?aU6C)5E<kP&4<Hq9Q"
    b"8VBV<l~+w@)OBDCtca_uX-C7NuxOos$u5Y&g$L!a)H8*T5wns&u7>K^Kr>laA2MFyOyR4-0=bO2n5?Hx^&ua6H2~GB3fK}*AuLk-"
    b"6$A1UsnQYf+Oq(MtX6rDekQpD)y`xY=GQ>?@*^O8prT)^{+~xgXE;##Kw*5`E>mE^-=<fA3k5|)e=qM46%U24VJVSuL``Ip{z@6&"
    b"ev|gUOsUvmyM`iL#0d(LIF#x3h$7g^*VNwyojwE#eHAN)1S+=q<2YPX6^S#4vzcq)D;qkFWlaFI$ceIl41K#E?<NVqtZ;z%$G|H1"
    b"WT_y$J+f@fn!`w1AA+^3N<)f}QKi4*<z3n;NYCTGc9?%efn7!l-<;}bSg9tEb&%mkcMUK4(w;pp?73ykstM$*iS!DT@zDmvZnScR"
    b"j4$3t2<P2e@2*|D0;&A^ynS)stKGG4uJvB)0{<a#y?d{BTAiET=N*mxq)jCiI5@=WsORWtGGq(K+*nv+K#eDgu!)vk1qRllh-J&E"
    b"H0a1S5S_3gp=3aZN2Ov0bXn5WgiOGONft;tqIJ!HDl2h9j+P2fI}lcrHz-^@BY(v<T;mT3MS{R)AkCO~iVt9|*{GrkG$2(oYg~-*"
    b"bRS{JNKi*w`?B?$bQakslt_f6H6-HQ8Uji`a)k2@`OM&`?7=s{cHo3Vt7`v9u=O)>#^>svZhB1}VJj6AX)QsM>lpBsydFA@2tuGj"
    b"#=wF?)@)fSnphFfZgnx*#F=s&A5kC5m}~tJK(bd{RyoXvwqPOBl62ca&xAkR%?H%>w6`0|v1LJPn>)$Camn-2!)6wCog`FFrBE`Z"
    b"0|$J~8zl*LqTmA*BKtPI+AGbgGr*P-U~wR*oM{QPvxq&|d^Bf(e;+Uj5^xtd=Q<To<vuJg%>T(m|MNAd)pzX%;=0$W-?y*s^!w|N"
    b"tzP@Q-D>W(up@+CPpV=4jpnXlpRrRSNZLF-xcu-BHr5Pz^_&bch_ayD$Ue9nd$R(VxCxhlL5g1hNNZd17V@7qN30eG3B=pkaB5hv"
    b"w}|B<MS6F7l`>!V!RHoLF({7I4upuAB@YyV0=5wWldsg*ET3!bomREhUa*+kdU}p$8hr=K4Sx1@hdhk*IH{=6=`<)5GnDD1LZP16"
    b"p?>H9-D5w&^SP|EoLOrsk(7+;(1W^o_#_R{VO{WyPAH0ebfsEfO;9bX8tqsvqd~}U`4NOZzJiFQw@?aeirK_RSrV=I927VtA=+3x"
    b"C*8BWM7~fgm5)zOE3b{g5Vpozz0qu)C#cJz?C+s)_I2+GYFkW#9J&OFPE?IC`uVkP&UYWC(ve&6D9?q!Ei7i{BXY!_IXVr3XfD_h"
    b"G&nIX+e4WOVM=LlwPQ)8@)0l?{t9Y}cEs<U&D?$eQUkT{5Qa^gF>EopxFdM{uoNi8jkNaNS|F-i2+~1!0P&`9R)Tklfi=P9E*_SA"
    b"rXp^tsue;;X)z<Qr>lkWIC!*v80P(y;L-fuN>S&{nF3rs1RTp-09%>Jnh_(tIe2ZQa=EgcHu2=B3=Bru$`65FLXAS5>?rqSjn-2l"
    b"MRVlPK`kg0_QoM!OJaqA5i$VMye?*<d{+7TaCQbtutMIj?hmCKF+(Uk(3%b&Qw#ne_=185plI~!JBW!1rwy1ic7j2#8O0%1I*O1="
    b"0h1V3JVc+W;t{=vb3t*+%9}V>*eiB2FYRB}pki?S;3+4Hn;-z4`Q<7h!l|;`A8wVbP-%D9ix8aBepzJaSw-lh2n1>WMw||!=Z{nf"
    b"R!<ugI8OtY15R5FO12@G{=Cz`?z3svBb$9@cO7wSTJRv-eXyz~P$|5<uU)Z_nbr<C<YrFjVuDY*hfvQ^38;rh$8+9Ed<WQcP@{^d"
    b"Nd8jT7?@Mz(Xv->f`^XIW=K4Nj%!%oTs`WWQZXry^aOMZ*dkotWUnMTMVh1JB28*twNw<fpm<eF7VuOLU!=5*Fd(_jWqhx3>C=%S"
    b"ode=CtN{uK*`Cm3uVA9SaXi1-T8G_c&8>mX--5HURrn2=G#uQ{fj%fS03FU>0hf8DO+nWr|8qCcz&*19`TGW#?)62h4@)uW&U{ih"
    b"#-ug+QiLxFoQ+jNp|hm>j=xl((6_ZQ(KiN~jspb?vb7?9NidxtgI?LQVBv!7y1-ozSHp0TqAXIzB35yzJEL%^vMhBXOJQ_{9WFSM"
    b"1x+ltv}_%1Vrw&8(v&5~vgB+S>bWR~P^5t;oFT9xdjT}L4r8$_3zy4O*ba}RB8ybGz2z*3wMt&jm?6FiByX*yESh@Z+R$~fBk6k5"
    b"F=t~%T)>}M(64<Gu(CC${3X9H?5D+nWyyPcbYNj%(zcG8r^%Za#V3H?w1ov-C9jr<@=q&kP0EDu1$N)6?4qhYeD&~vrUW`lBSa{&"
    b"T!gEz>${wn@_bSaD}WbrS)xO_{C?!s^9LcQgWo4w+%NFx3ZO?p##qBF|C+CCwdAiOp{^ygU$tZac=a5DxRC@Yqe9~00w*YlhJZgb"
    b"DGoyN<W0y!&}a*9B>f1ay6w2CWGX~z4^Z<A{v5ewz6yOXg4Uu74-)@bNNBITUZN=P(5fyzh^FwwaUX5CCmy)5qsNOloTkndCL0o$"
    b"g%8qR!hu#JWMZ+!Kxe^;zP1;pHx2{#KF5h1L|S{5)@a#Ou?}qDCWvTa*Y**=gz7C*zx?^m+b!`iLoBUQg|t>oYeC1Fcui!0!FNKG"
    b"r<N3H9YA3BeN;S(K1BVh6-kTs-j@UK_k(c1Fen&qB(S9{GCJP<b+mhh0eJr=UJxLXU5iRN+EC!2=_H>yn9(rVC}ygvk1?YM3(h{v"
    b"BHoe<wSd&Hcuo#T1tj7hXg>Sbg9Qt1d&E8)5xQvH6yTO*!94r`XnsW(GGpY;1K~fRsyG3N6XbL4Qg|vAw_*ZHxyOeTsL^7r#<0jw"
    b"WMLGZ80#R~3E7S(`ju8mrC7xC{I<l(+tGnwb^b0Sr=kbGI=^Ta7<QVOm<x(o!n3pyk-!}Oow38DxkZ-^JRqmANG}L68}45+%tHZC"
    b"*^YcBJT|Jz{!F|yj(Xk6MEjJeTUCXa1NKNUT7^i2yE}0fm69ZpsNIWRBUjFjEg2d7p2mOCY8neO(D=qN$D0{w5*WG0nu+7U6R~i`"
    b">C(W|#>RKy>$*@{LjJVGId%nmXnEoA0aI41&1MveK!O4_ZL&5%9!u!47AI)=0)2!(IscQ^?4`-)veg8x%0!6Ih$TqR4pgqCw|*jo"
    b"xHLP@?>S^uKOBoffW$!Nbs`i$DzxLQRsD=D3<yMr`TOfOdMtKY*LQfTqKH@_0wKBpHukH!nb6jVuCjQZXyT?44?t34{~(+ze9x0^"
    b"&9Fr0?fcPty;#dc971vk*5!)yx6&EG5z`x=q5V`RER_f^6`zc%LoJv<?ulauR?J%cB8zge;VYHalHy-i6G;VjDW9C{?_!5ZkPOyK"
    b"V@)yGBFMUHpgWwS>AjEm)mMIrx(z>%>qHD?iKhnZWD5S#MHpb=1XwX@LgJr8jHZ~6fRAUSjTBnxSar=YU^bsaj?)S%mRTewv4i>9"
    b"CZ60VhZ+MqIOc<m$als4p<m}RV*s1bR$6v|=D@|!SUPCM0G@_{Id5n^i4+VNgyRE@G_>Pzcx@1KE~F1<ry^wbKewl2XzxF_`GWkj"
    b"cmHY0Lv-HPGr&tNV}W3mWF`Z4KA@1I%hqo>7?ZJjR)FR(Qr37QqecrS&gEqrKbQ1L2o236O0+to#{}%|D9?)+USV-eYs;xU9+RDJ"
    b"f{HSC_)q|OM|>@MUrXNCviJ4a`+DjfSuD}k$j;Ww>0&eY+J5boFXVk^90V)HYVzSaflR;4<TNegk1^g1e~VT)togY36Z5gajkI;A"
    b"w|;9i6mo%iNs4Z(&}S;4?%2JLEy~}4s6vjL-&Wpejy=Z^3}+1seQLo!D{F|kNThk#(MBMct~Ij8ud_;XEzie%Wuoha#<mmHAprWa"
    b"VXLUs+i!qkjYpG!AOMWfqvcR`3k88Zi!TARlf4THTZY{~v$R3{#V-6klh>~Fzyf3`SuV)Y!@siJ*~XbD72QyFTwOf<xXg+apGy>n"
    b"XLUvI*E@gIjn~{OQC%&N;Yx=pkvL}}WKOOpl6w6kpydFlE5w;{xWL=LV6#C$xD{-FYRtxbRweXI;AfnYL=nZ+&|7l?8x#udIyZuL"
    b"tF&?ejUUv#ln@reT>!2nGXz@oj|Qwx_%r5(Iv4Ae$SBQ#?chC?w%|5`iySRpm5Sk=N-pZc86UtcHfFF4b<El$`tpknji17U2nvy9"
    b"yx8{;MeL`F?wx*hQ)`lN=_JCC8?NCZkGMMM5VdbE4OF?bt4=NVu~UP^{rkoOL56KRn<XG&`ON#2P*1`=Gv<}f3n?-iB$NCGv`YTM"
    b"X9eWzi_$VZ15_iz#Lu5P`IQKvnkbOQD7(V$faEjx$MNIm7q=bI|5r0(iQIB#PK?<ZI^5%!lr@<VYZ8`%%)g<|fn;d~LI4a?S&EOw"
    b"5z#?-h`wdwJFn(pOx!F6-XNHkACQian5pHjN8)sfoS^AZ%3UrDTPh@CVDplTcz_(v9i%@B;0cAm%)p?`C5pZ-@T<(u!hF&XveIM0"
    b"1C8`p^iUf;`<tgVJxz-o*|!kIRa~(RG?;~eOj?gdMzuk!@5R`J^?_WRMHghSl|MptRHI3#7TGRd`5p&|_*}s~nNRSzEz27rj127x"
    b"^?n~|n->prLOy5o<|-R#^#;%EVx|>PgNu&Ub6POui$Qvo=>%K4A~{$rF^Xbw>*K=}sHm90=Fvib2kr$PxF@lJ_PoiC#Tcyw-{UaL"
    b"beC&*O@?}K$-|ou_fc?78M9eZX@C}rN-$@kCr8Eo?oi&ELyVz<3FCr+Y6h81!c*hhkC_*y6$@QDaIhsPH|>#QT0ujs-DL=}-YS`j"
    b"c+Uq~p#nmCCPNK-5(w#DQUp00;L1a9!oT1{fFEOE=`_t`s38lA5ExdErJ{+-IK8h9KnPAsf~dr_<{62r3G}*IVX76Fmo!CqyUE(z"
    b"jB)IUy+$R;cQ)STjBK!8qNCeMXw}-e4(%f{J741rCR%Isd%1S+HV4>WIyqxV=>)MZ$e}BcuiW$T&_O90?Hn>Q1&>V8z*r?SBgU4A"
    b")BE6@BI85HG*CNF{BM>+e~vQ$TW4)9vH86JaqRKvNvRS%9|iGqt%C;d*tiq;47K#0omzxbj{o>*WlqH4{n8~aRTR}xq29Ohcsg7!"
    b"h3&5(|IUczy&*oUZS&dewr~uL3rb-A0Yw2}?_Qug>_4~&@)8abC%vPK?E^ei4thZ&^9>|yllq?<PY8DI%HN3sHTn>;k#ev33$0D+"
    b"7<d9DNoJMuRPs=I+(mKG{E8?TyMIU!GfI5@3j|0`L4k>8M<E{~oae=QYObxJKn8Eg(ypv5C;u!fr`M`&N*b<Uk+YR5?HPg+K?7j~"
    b"Ntok}NFU|1UFC4sF+d-Xz*6E0<%q)ZYo^Mn=H4#Zk|AqIL9&>^5lTffxQ8*PqR0mMI~ANvNjgctAHYv>Gg0-g($!DVjj|)UkbB;D"
    b"oQOw66jT%b388edxO5Z2<>m`WQVA^(mV_U6YfEb`9q*56Qfx#YQLsd15{1g=^^~%cnILPMm`-D64DkU*LoZhrI+nW|UV_xkwIY4)"
    b"nPqo^)j%8peI&iW-#@*VDXxwGpHjhr+(VrdN<pNYDBww@>frGchJEq+8-mKO-@{kWP>R+3X8(m7zfa=<k!NVElrq36n0p^3ve<0E"
    b"76)&_rvqg-H<xHHT;$}Ka@%UkC*I#!iGJerr@^2OqJCMTDu+!(<|HKybc8@jtfZTNH9`5F6Jcj1SG4x89vZHC6rnC9PimWQW+UrS"
    b"o<;!|NRv{hifx!WX~0{paPLI!;Qbo-&`c^J`MkT{R6zTKs3HZoNYcSV&LD-^U`oZP!o@)0U1dvN*_}nvid0T($Ki}N1OE^_PuD;>"
    b"+2gS?+FVW<t|$i}L#d2(KLm<HaoeG8G9Dfr!%t>%5Cb3$BZV!~*Fh=;!%Ai-RvXdrR?CyWIlSWU9HJeb7##6QT07l4Vk2&(r^-lw"
    b"{nG=@`|AC^vDX;ujQ$~ieXI)Rpm@e>9VyIPJrRxyp7W!S7&@4F*Iwe-)$I<Q<Ch$cDpt-EB+Q|LR2z>hr=Z`JJl=?-n<6C^N*G{s"
    b">VblVXU2RmGC&Kp#_Kb!q8({TE=^CUf;U9U@na=ZE<U~0C~6goSfxODl#aE3ik|6VsgTxA0&RUu1}S2WMzg5a3I%LVJTG|9%i2Gq"
    b"G+9ydHT6sdD_;GI(rkWb{Zp^xiC6!`dwROFI%AwW@~W#iiliS8t$>d-qQQ^0!Qp6AMqS8z$SCau``9a}jJo7KE$poRv*Ua1V;D%o"
    b"QL#&7!6`rx8)iX#w93vh?EJR)p&){1?>IORCZEzS@(JLgAdwb90f93X0WHG8j4f>5p9y1Pw$^O6%l+=P_5-wOoJ4bE8S9|S8GcwU"
    b"V;y<5#MGq1;sw6}-AB-0AU149C_~0u#B~=o0OF~HLNj@fRAa{JJymdW5{4B;drw7n!33~RQwS<_9Eq~A*l**;ib64Y%wPxTw;FDR"
    b"d_KI=?D8UtD;T3zQ$d7b)!ppb<G&bWGg=vobzU297Q=O^${wi7$Y=(bm;>fl3fNRAv{Z;#%*bcsmVggKBXwXSL@+cENenFe!1`%q"
    b"-`B42NEOe9L8sbHZw1_BpxFpQ_trB`^>TQG96he@;M4-(J0LBEDHfwEN1`Q{3lvVAW#kHeG-fe8@pUA9$8!SuM38<YYmC_t0?ov;"
    b"NM*1zf`gby;iTV<;2QW*QC<vk4UZ8+Uuk3lF>5LgM4k^)WQc6{LVI=JJ^)Zb8?@CF<0vG`r3(2D@|iF}Zw8(q#2aB0ePJ>8kT-hN"
    b"Bp4B8MN2$BktcR;xfLi<jKWvX6gMt3L_ue2%-0XcUr8l61c543NV)Qy9HM88^(a6o?^TE*2d|CbiuQN<GQ7OGfgSYZ!|6VD+yHEx"
    b"lyejvOrA)!tNR$-VB*`A>#FZ=0daVAN#!`2Qt-nWOw=Y1nijShX9yq)IHc~}`QTRnE&%pk7u47P481O@uV3=(xOH=U_7i+NMst(X"
    b"72Mr%AoO>Vx;jZk^)(3h^{4jU!XbNa&`P^|?_D`X_kA&HZ+17~NObsF!tRxw?O$EB_b%+6TRjFc_}R^ly_a^(*;B-BDGqg4qdlzq"
    b"Q@;y^s@r@7oZ@1L=nYrli)ByDEC#t{oIn|g16LXh%9+K~k+`!XEF*ddIS~kPq7V`q%xguFP{2Oj54I<U?u1jFSSQGsc5ZoLvWuZl"
    b"QJ5$^wty@&I$$e*-_s&VL4H(2p`_TC+P@0>x#VakIv6Fpgp$8F#74GN@3m?lFmhw5B?B=5sU1TOiOok5Li4{FKP2++q@F*;T#GxH"
    b"YjlGyYg1ZtjaY#}d%HnVHE;>P7-8Ldin4A!kwfk2*lQ86F)pQH)(iL-$hhNEiuh7^d|LeEC35QiJodjX<^#W3+An%GGuF*Kp-EKp"
    b"+h`WswWt5W5S7Dz&%UuOord)x9vt1Zme1!S_p|)A5K)m7v}B-qO#PF9XQng+&{#@}X|0$iR;OUDc+5PoQ1sp~(tJibe$FlBi^62&"
    b">oW*Hpv+IT0UY{t6>^p>7GlSD8nzvkII;5%eg+zGPmp|IfpfmoD2s+uNFAY!8(y{tj*pv;8Ad<@##0iXxCy-n_@p0f(^*rneg2G$"
    b";{za4`1Zf(Tlq{qR?*)2&Q;PNBKlsxs|MbmoS{J++Bt<U@OJP=1jgmvHwZ^0=4Dthu$$pD8uyq35bHmTOA%RHT@zM_bX5X9jiFCk"
    b"+$SYPLV5Cx!-CGk+&j3q17uk!#gS#c6h)SvS8*X-OqbKgky4||tMSY&8d)N~S}TjTJ-whPo^aInu{^x+)n<FiZrRGE_{iYqAkhb`"
    b"3l$G6q3je+QVL*zf|RSq#2~S_ABlSrh+!dSGzMM4Pd(UhsfCO+0lF&TA`IFn_DFt&MOXHtcx2qbV)k%9?+-GCAV-M64vRUD=<~tG"
    b"!3g29B$R|lI-g%B1Kc6TPFE7Ap0bv~j06XZHDarjB{+ZI1<r{q_0L_UPGzZ=yGlhkz~Z~p*lj^27*f<+D?^0%#{i%<hN5TK?xO&5"
    b"90!OxOL#X)bW2`qr(!{fN`8L5r~ZC{u;06C=lZ=`{J7&<kzD<zn`w7C(aS8zC>~>|z4RBiKo?I1MiP~jz6VBnkRF$!ChAl$6U1(`"
    b"-NVB^oiqDb(0&en(`B@rMvziy$z}$kL*k6a(IAE%O3FBy76&`&XU~dP_xqhq1eX6`XJKXG?;OW*3{ekW;wG=+!+X4|J%yD-^^24&"
    b"naJQEDnDd852f<_c+Z};m!QsD*Ns+K*TT;);w9hZfe}s_PEAY!KIFk>tX3A@mNzsot|8a#)YNdOY&6iPfu$LtMfZETR-<-xm1Aw1"
    b"{kf^>XV_yo-I+N$QxY>g?N>4*yd~6o#zh#vKP$;o8q~;;3JQXp;(oj~m%&_HY+dy^w;ke+MTs16T#2J#bq@w|!V~Uz?!!=661tBK"
    b"<1FDF%kg3rJq&ak%FvfXKQ+wkkchV&QWhZ28Gx}_Ar=aifRRurX_y&4ar)Vr9eTrpGP7L8aRn=+LxACjqYkxVcmalrPOXS>92Iwt"
    b"#0M=f0%!vz{F9x4OM}E-sLMgDVJrJ*PUt>D#q=gFq%V4|n@G2zH(T`etOop>6lcz(sunV2PYuUduUD=EDyH&7+ST#S>~&O<S{LI="
    b"xg;=T;4+x+;uWzBZEX#|zruhGTxr(IPoH4`!^usSLpSNjuSlMBKO8-I1y7Q6drmQpPg5cl2}iXpKvvP!%7{gUrEm&lZzdvBAV>JK"
    b"qJt-ti<pr8u#d5$YKRe}!i*%ypCos1c@*9Z#fCAwgOBF5in$mAF%mM++bu-F-s}|@EwFjaW3U+^9pZhU_E==ER5lbEOwhqMa5;|K"
    b"ZGe7|xp@>B@NGD3YE%#+=LA1=>0u-;`O3p2wV)UsEk~z16nQVNK=9{D31>zj&u#e@H&=|>M^TWX<AlS%43mw?Jhmfv-8bnvUDFvk"
    b"^_Yy_Uh3?G4y5l?lWHUcCMMl1G+L+ZN$KAB$$3hFDQ5zkhldMs{|0{Q?n91-oZ8eNr3ZD$h2)Iy-Wb`0fhApo#{I&W0L<@}cg&&&"
    b"S0IibDchMy??j1A;W4^KQv?7pSh}NhZLU_ErINNm27)Q1@5|yZP(^vZQ@$(+k&9!`=Kd241!o0qZ{wBy1GFa-FM0IMlg}bd(STS3"
    b"6ZxN%_rY;z+vrpMOwp*`bomylk^&Hee6jJ6Xu-kJ=$#+A0>ZSv3pHM@a<3@~g5M#2k4zO_u<=sVfviV%x*WzJgFAKvXHmM2@_52x"
    b"4+(VF-#7`}bQ2`rc5m9(cZnV4Vg4C@uGH<d^!9cCu6N&{Ykay5y;HkuT*fz{%+Yeljd%h>P?ikfliLU}<mes#FEQw-2^73q6~T8R"
    b"I~Hjw!s_?Ui<W|M|42Os>JgFLjROIqYPjxjxv3_)_g7tOVXHBYNscHy(mH7`TJ;Tvs&ZZdq0FRWa;pt&V>QynrS8@GO|93|yS<z9"
    b"_Ek$s_ATF^e{x?&wk9t5sd{((XeQ=OcC)Eh6P=r8>q@`5zKXjEibORXMK!1D$%$z<Yn?uP9^w_Uly)>43X%b-ooeFdx~1Q>8z1y;"
    b"tEcx`ckN!Q=_7Btp6YYss-@Q&4ZOOl6$2QDe~CQs)!=nBD1&<fmLU4*hJ@%o($($8H&z)R>Qo=xCLcL>f}0+8`!%|CzP3IP+?3`l"
    b"g4G!`oAd<4)I+9{KZ|L|3p7`%p^WXlfcnR=^_dY>6ZNZ`#)npuvu@G~#T_&#%yLS)z0@IeSW&AQ+g^0-9og%(*>FS&YjjyCF0DN^"
    b"w3*HH@p5A5)6v}e)A{XV0_S1Nf)Xyioy~l1te%spNZlwQUMIv61@RD%%Mhd^bFjfH?_7rC7scu*C4e?GvW&?B1So5WA%ZrhCFV30"
    b"1~uaas3PX%ecX79Syq*I_OMVHd>$l4w*W6N&bW<Nuq05QO3-G?_hXFd-U|APr+EI_l0z$Ni)oekG=1A&R_Eq<7eyf`rV}naG?oTl"
    b"mO!Ny?Te%8V=6(13q;*0!MRD~nBOYOai}WtSC=>F##+aHh#GiMc3k$g^WE$zI7X<!s0Bgo`O`(Y#eHPIqoBJIcz5)#hH$fi#Sz)C"
    b"Zx4O(;ukIR@B2V&-gRKodWZ3=DB4fN#ga*4PFJm_mJ>(VIqkajvDMSguWJ3v6g1MOEdsL_t$ueZ$2r?^hT4B<<>Ko>etcTY7fvhV"
    b"*A?^i$>7u&oRr4n)7P&{Wpi|rFP<EiPM`(n*~$J6e}QJOgz6(*q~^6({$DyweAanPLlr3K48^sU-ZxnQwyp6Rr#J_#%8L_b=89m;"
    b"Nlhs`L=>#7iG^u32p7EF<$5<A?f?EStz)dd13oS-%UpanRu-v`RNESC03HDNqI>mNI?6&rbj9)zQ>9>9yWxi2le}Gx^fFFqh(XC{"
    b"gPWOaQ)|G^j^>*7N7yI^D{GkjH&62m99aP<z1M(kyGgfK{DWvLalcHU!MD^ZHq%<7X+JH*?*{(9GRJH2yVhi`o#<JUseE{Xg?dDz"
    b";z<FYeCX;eR1UpoT(#u@&oIT)7M7fgA7%W}@qWDcBaYTpimlO(p`;?=q**4dCVypU>{90cRWpqbtaSz!>}-U)2IbSn>nz2kshTmt"
    b"9EEGq-Db%bRG#?=cC@l^#&gzUn1hWNz|eUo(@Aqi#^q$Ef@1MT4SR{fyZ`}J@jVfRasE3f$FXv+@aYT+h~|j1zmUL}F^0npWmGGk"
    b"b}oNVvP{jf+`CIe5||qxd!T?j1j)?+QzLLC8pW-jq}HSF0fB$!E~LyOsPdTW$GbaaGXPC`SN0dWL9|*7CV!#F=sJe~`d{H(+PDP@"
    b"w<-Ae3y_<G=Q_^i{Y9LGv2>=kyBCWp!FGrRgrn+VgIeG*Opq1x4hJ|v8$--X5Z<Z5@G(YO6Y_iT0%v-P0j$y#=-mjHOf1ZaLAS=!"
    b"T!_NK1Qp!vQB}MS8en{b5+)ZeDP6(c8oy{Q<+|Z1tdAL<=t<kkSbL?CA|~zwI)TEk$i%E<%zBz)$h#OD1^y~PgfBspI8bLRMirLR"
    b"p9u|De*E@E{D}55G2{?2xuKMJ(qbX0=B04pZroho?FQ6Gr=YL;t^U!cDS-y^(FKBps%Y457HdjG7|8OBkNiR2cvh@pfP89-?x1By"
    b"BxmPSk&P*_>wY|y)Z&y|nCqb5_L0I4BCSqI6?b^BOsR;I+(Jgfm_gUW(%+BTbg<JRMt~pEvCBvzx`sbq8<B8Cos}wLf#ABlvbkCI"
    b"?BzL&&J#}W!l{@<m`ODP70Pt)qIf?$qmyN2Zo@S__9;VLO2GvqUsTR^GuA-y2$%YwSWs?pueb1hj0cmU3@r<iT^JwkzU3p?m)gIQ"
    b"JSBLv$pKunxOlMcvnc%T8?6}0pC$BzcFIF;ar`-=_KPF!VxuRdi6)&kxT49OcSnQpkASklYui{1G8XVZbUTqJ7OM0^?a4m0SDYa5"
    b"6^T`>?3$x2C!L(EggJokhNKzd%}Zv9oIO)(G7q9B*K=#e2vZ@x(KZWtd!T3v7BQmA0qNeFp@~5xw&wkk)sHilYe~+$``A6r=Zm@a"
    b"-N{Lzl)Jm^pO%hGxo)FVsGJl%ByeU}hEYhN{)^BfBr?pMqh41fKohqaEzxi$+ZWFU#^SsGSx}s#>zk_ni<Rhw6trWKTlso}LcZVr"
    b"qCOxny^{JnTr@1zk(r*VhLa%~PlkoLzICsVk7w`_l6R#A#YLEeh{qdwxr!cBz@r|KhRdZAkkS6}M@p3;4cA_djfIbw@oB{BjvJTK"
    b"vK?}=Ijp8m698q+;W|dtaAgazi$qMhy$ZbcPiy23xO3|Z9cu*#5`iUeh}6_UXbf*)Qf^4lu~Vy;kdTHzlC2zgZ4TY*B=9Ax%6rM>"
    b"F_S+b78G~44XzM^!8d(SJ{5r%v5vw>aSffxM7?(XAw1IXuJMZ|nHLg(R?wRLZqZGj&vquzJ@YyEtH`(SY@BD#n;OjPdp9-tu*5Z>"
    b"peG&T15^%bS6uocvv<rWow#OfMwX2Q0_~ZL30|W>i6`+U9a~$Y9f$n$T-_ISA=q=igF3WauI#Nf7yFCamc%aeLp)OCK_@&Fh>=<q"
    b"eh4&E<Z&p|ce4l-;T-Mf84pRfH99q+1jMrTzo5P2L$!<pnhcYM;DsR{CWSJ3tqc8AuZ^cl*jk820!t5x5TzR_M#mXI@sUr(iEt16"
    b"GYiZZ(Txr$3kO%*|JW+?#j9h{9SaEWX_m63H$_3}!&1Uc)jzp0lONoqLK7N`F{0yNJ=-RE$`!X7<uKIluRmPhe7e?>B=8Jpwu2|J"
    b"yRL2$pQMZEv=$g^Djs(p4dcDmKTTrFHts`!AU$3KF6E6(XSlKkW{~<s>3`6rxzf+#EWvmYC!<pAO5m^(XWj@yh)GaP%*Z?SNStws"
    b"YIV4&G~Z?Ah^F{QL}N5KQHZ{$6M?B0F9S~_nvyqr!O+n5(Yv|QVX3$Ku;uCf%Ubj16CGpH@pA3Dc6D>1-}LnE<>$m7LE-<Z(Ig|M"
    b"EA#j7PV=Q=W@dfINTh91gA#N^1iUdv*DA5ak%e7KM9v;f{cc+mslR!mKA7l9)NJCVZkRri&Gws>W3Tugxv7DU&(wj?9YAFf2C~V@"
    b"SWd0sK3O^_Gr`;jE*Kajw8X1QKEU)CjIcl`2CB=TvA}B@U))Pk7iGy{a_f__?|!qP38+&=sWkfA1#Yd4m8saFi;73u1k@3Pn28Tk"
    b">7yCg7DPW{dGpp7!@LOJ4`-YlpAa2mHwfb!KcqgZ{S@Qu4twh(KdD3nxBIJmWtCWI{GhELBpxPqc}}IdQ;O1%;{K0*KGG+|FMb4!"
    b"xd2`s4FW0@Z?zzt3M!R?;l1BKmZbXA<*BFRc#<V*aOrRc5|<OhL6gcYqhgK=Ctp+9k%<nI$;5D3E}bUQ3C{5AyKr27LM`OC<@{NG"
    b"dz|0ZPLy?`V>oN&z~lyKwt)vV)I~<{bC?t~PRyw+hB}Co6k!Y@A9s!}l>DhC6ysXs0}OkN0)i*zV?^W(FS9}qee@v`H*4H4_+k=%"
    b"c@1^nP-7eM+}(?L6BY&xN|}IWdz5i(bVUK-f-coUY$MCVTz7)m(Fx|rHaRLp*irD_L;#R)?!tjSLH}cWHAiXLKoOizqDXVa(_>Ir"
    b"XR||15p1)O1_)<q>Cnv#FaP*CTZ3o^Pc}z#qdjA%3G$an$^v-taVizK@LcT|#R}zTyxRVN*T?h!TMRYM2V@WS1PXI&<^Itqj$J5L"
    b"0$T=_eKd8?oDyNf;3DoNvauyd){T0PW2S`@2U1x0PU9u!fzyT2R>YO5#{rCq5NpE1Z<X{%0cj3iE3O;y7s~$X_)Lwe5Q*@`nbJoQ"
    b"hIFyV1)%#gU31T}U3W(<9v=tM^}j-CWFqhoqlpKO?|OVw-bRVZa&Mw_WNP&JW=&VyY3=j0U?!9d9ajcyLh2=aAXpK>BvV2kmbZ8H"
    b"e)Ae8ZzNF4-OETWYgbvVy%sm~D$NZjFFSFywYaHQDC;(vxqy@0{npdgHnr!2#kbj(!pTVKO1c2vieJUne2~jDOeHcmWeY}LXgO%q"
    b"9mObt0m!1W0eNs2V=~}G0)s-Wkk@>-p~XWY`U^9(*t^YlcFv@6Sl7`O226#d&RR-D5&sMtXcJl+3lpzt!U^g%bDw%DiSNgVDyF$X"
    b"A>PBn&%lEqNJi}5UDv;>9ewKU2gKj6049QeTf70sPnv}>4)!dm(iUaI4zl|AluNOrqwQ%7^gn{JadgGpa^@I85;H;t#f3B9-Ul4-"
    b"Uj<zHZ4g(Y$|n*1+CR03(C+_zR<&S-Qo_UKkj87tN2r3*xeY6lBdrfIJP7BJ5@|IskkZ#sG5<y^btL?8_)6bRIH4-kddNH%s-ns)"
    b"?%jY1+#g`*dPDd+r>QY+>t}L=?djtFTKXXB{j1u?)}DU+!dKAYBB-_zbpnaN8t&bJGV`gI>oo=Q3m#j^&w<m)iH=wDen3jw#22jK"
    b"N{NO$B<ta~okfL2NBm$lia|$EK2&Aq?8IDCbWuE!h1k<R3Ufu@?U2@g{l5PhL+XA*y#>Cs&wrK>uwn!yxJdqag7XcEZ#GIwEbdAj"
    b">W!_ejt#{rmCGGCu3EF%)1hAcPy#etWSXUECt9N0R@lreb;p0(M5^>%^_hcW@KVJY|5J0@Yt?{*L@a_d_WM)Q>#a}!9J4HY;ApXt"
    b"14di^>CwgylsJ7<S{Ima7L<+fX`pm?|2Hq*KR=P;+$U;)AuRvYwDKuX)Wmv<oxk<}iTM-m`}wawJwo3yF7q<(-`#Z6%tGiUC+Cfb"
    b"Ad<XtZlJMdZh)3GLmABUOBb<|94`k%GCw;QVR(S$A-b`BrJ^hlfoUPR5m6Lle0eB)3UR<_*S97MV}|!YxmLTTxyBfag+(Dg{m<8T"
    b"m#w>YL#ws=WXsAq&x>J(9sfy+yKHvaB;{!$$Viy&girR+o|-GXNJaoFENy6N;`4}3r+ve*5?Srqv?w*SaO%-&%?7n4jvWT()IjGV"
    b"^vhjoy}K*T0ks*#)khO_n^lfLam*Fy)z%N8ZaZrBQ@@$*7p)1q#Q-&PH1d5n&82dY9*#}gjx*lPqI}MdQt{ea3`IEi-t!KDud0@4"
    b"w)>5n>+4qIPK|P*LgN)k))6K!#JJ8eZPC8eW7Mt8#qe35{)jYJO{s~Pmpn1L^fQ0Rr{O>4a!bJP0`Hjvt#V@8x)C-;2Zrbpjegy_"
    b"(J$Z+5Km~Vevn%?qMZH_syFn@FYzPr%3em6_2Vn-ofLs*Of;l}P<waZKhqx9Hs10&u-1+S>MrIfz!rH$;^RUw&7S{g3#SK#Y*bUl"
    b"Gi^CstaXl=!1fBS&+?d)cTO=h#ZwKV5S(XNr*mN!&JlDewLKpDlQmjTwV63ylM(t%E(*C;aH~QGzagpFBf3=0G@Q*!&4Ls;;R2y|"
    b"H+Quw{i=NpEB&8ZvLNm+h>kyWKja9QES`#st8(G#^}K!A?CTO1tRX>Lkp$%~C^b?MkwbyMaSjd2<e&Mb+kdFyJDE-sAE9^>rNt>F"
    b"U6U^!PCS*x-mJxRV7B!~FT*Si(^rg1sfvvSUpq5j`-P$!dMD4v7t76BoHz3VOM6#K;uWPs`O+J9)Is!$ZrL8`(<cs%);SPn_?$S4"
    b"2{KJ!Ot!5v@^td*G@s0o=#C#p^@M?c(pSkG>41Z!#8%?WMce^3r-VALLtmo~{sDV<JVvxE90(}1I;yZSf;CKQhU31WJRZEaJKd{R"
    b"r*)0|IHDE?G3v|d^Uu_wp{&+3AFkJ?z%`!j%XlsAF`q3RpK0Cpb>^z|v2~?2+ZSzEhuX(>vvs3=YTv<f?7K0x1bz;~mU7+8&oY>J"
    b"$a@`yZu$22k2r^2Yf)cWqlxD)-00qCTqBR`hwPo!WZvQCn!yxnm=T*#`{^-z*=j_V+R|FcGrBwJ1-8&$L7%w)QmpXAT61s|n$VxD"
    b"^#TN=SL}(*5$*`LJ=Q)#S1>ZhrQ~RW!GREvrbE!dW}NF@UFGDglLP>4j<)@~PO~reehp9~+=bCsd29kTtsg;T)9e8y`39-PSgw)E"
    b"urExBU;rX!T7^y``Iye(yOyaLP8NWa0BwkjFAgP*V)6z|Y|R-L10lu+{5%S)Jr99i_+*c6yW8TF0vKNiC<Q+66K1q-SMOfwt?OpB"
    b"fbQuSikW?s9fsXL1LuWN42>Cue4#R*K#|o@U)fJ|JQz6oqlwpPpkX<MU(#`P_@xeXxz?w;34|CahH!yLsvlhdnUFs9o2isHj}dPe"
    b"q^ab>5qG;%fyaFXXo4d~CD@xd(hU!K8}aNp;@Q}u%Vpi8#D}DNTw0+2^Qo^gK0zU!R1^wvS>nbNYC+jX<&t1xSxp9MkTTNRBYC;|"
    b"1OIE%U6j`aEg8L+yU5jZm;Kzwey-UP{D82)A-lbcdS83AXKQ2P5B$edjzFd(>OHyMK;vnO_)k%`BXr?{S7fL!!Go~DaPgd^Ojg5`"
    b"RN*jfkBHi%Q^_IzRXjc>b%XNfV2h!a;N?^{AZ|}0LqWu|k?DJu)<jwd%GkH}8gJw_k|{3H@sK?NEKWcaj8#+@o6kYW^_i4(?;g{H"
    b"^CX4W)_!$2uqZ-{I}>g-teghcbFh&JZ8nna_{Tc+#yZ_OR>5cv9qTk=tc>_fxYf9^y38%uNVtNE&EV9If?l}xlWbF>2otl45Qt>3"
    b"y|m&~mkOQJ(5kYZC@X$B{~ANJN^-UNy1;B+g~D-!qgOOpdy2CpaFP)z_mT;E#y|uNiJdo)=oNa*Qm*DvGPFX&Z1^Z<2cW$H<1?pD"
    b"kTZHa1ipWC1T*{()P=0!++0sZU^MNeB5&`?cuJGn7IwVCTir84Num;TD~o}5Sn$InsgD_88zScly!03_OGFWAR=NhMt*+gYR7Z!c"
    b")*w;ld@=&a1OK6f`1=^`6u3G3Z@La>o~B`aC4OkR*JGu%ib5%CH{pT&B&NC$#_@JuAe-YfK4XPAai(72Lob7sSx*s{C6&ch9Ml9J"
    b"swK`)H##m90`(qcr^!e67NcUm4A8<Wx9>;q77uzEY=irLq(h`*s>*#PA5Hg0r*Pk{b`M$wpB;-k8oY8o7DWkS+$vx9?E^O~#d$Ua"
    b"wh%0*hU52N96ZxLAtYyiD!Qbb4-k5nGxQaI<0SYJ210>HwE$u&YD@LENT`GI{`U7&d-PR%JhYliO<zL;+S_5E=FUFVfgSNLq6hbv"
    b"+t|CkP^hCl;$Lc8kAb#axb}((A|YXJv!E0m1_tK@v;(0BFdqruP^3hED9Q^<d!T<|niz9|$NDlY6+Ri-GkaCd`x#P$c0qJ8a;z<D"
    b"NVx*(N!?nnc69|RD+!#a?@&f=RuSLO9HCO?<4SJutYCmXf<}RE7pp?ETcHGh$}AxU3l|DsUG`fz-Y<>yg&yhTI6@X(7QVZVDjLil"
    b"sMn}uvP_E$(HGF9pnaRxp5@T=ZCXnD-X?^KKrHQf#h$flJXyKL@KSlsL$F1fN6$O>79?PDmwCnl&sg9&NR<lFOa_X=;G2_?>ABrV"
    b"(I6zAkS<B?MFAONpB(c*e*q;Vg<JyrC~TS0CdcG63S-ZBv%Ob3mkSK)tKYLgn(17*2P%Yu@2OCPd<anDydiwt4#K7-F|6I$A{_jb"
    b"VVFiBR(=em`w}W}*ko9uV*CSq561dyTH`P1E3W=1Dh>alb%0jU<qdQwRL<rWCP8r`WdsMcFtjIhYW)vrQSiw28OF1HhIKWEb>YsA"
    b"yP{ryO$Q$p@)6Gp3JF_3Oj-f>FOoC#;R+2&{Ndfl1-p=EEFF&t*}QUu00y9mTe#?YUti(pU}4#Ku_X8Oz}@VEmdQ_wyQ9T}lL-ri"
    b"pB#w+V97YcH}_8KDnlzwJP~!D1B_>|!uy716bnFTW=SMT-`z_k{Y!-if>h$<U<GtjIHlY#)XGZ~I7NOD;*Ok%NK2L}gM7h%hU&5U"
    b"NQW^}pk3zgCWBU$X!kAtI6Xukxal{w673OOFRb4N2Z=hm0QRQ`Ioz!1fDu;EE3zdZXWXKKqcGeQKYkXEAHByTQ(abtVql}C#p59F"
    b"oSH%F8v?|3xi|E>cTrcG5(i@JYa-7grESy~J4+UmyDQGUqq(VqhDyweKVc%-i?U05iN`_7psqtN#R0rP&MreyAiHjaT`NN0+QwKU"
    b"$e~>ooFbgH16DEbxfixctErIEe)S1X;q#GR;>`0f&=ME!Pvo45y8E*jk$*IC*>~TUu=q#scNu>-Tkh}UsQN0B#JPwMZxL0zbL7NX"
    b"0;XKQYj@h$7kcaVzJ{4*`+B?Cs$I3ew3<3llP+Z}PIvl;C)J6LSd7wrX@W^f)`i&j!!OM>g-KuP=)#`wTEN+mhldpo3qA4(k&WzV"
    b"SPxqBh=T<BbZum?=F;PtZBPR9NHHE*OaNkxBgp6VJpb7%#eJmQ-Do^mEy%3qn&LJ06jI7`DhrAiMW;Ge#2g!bxN<(ic8fpC;-X$|"
    b"56wzs>;C2wXa3(2)FaM~^{KtGe%OmOeuaA6?~d}w$}k{_N<YSxX5$K`*d#+z;!GWFM0paOsW@4BsQlxO^1`D9_sGQAgHK{g`((JN"
    b"%5=WDv}eYO<7qF^Q9!RX?%E$)`qj;+sAIV0^x2_di)7D&l;e*)tu?L&-Ir=Xm-%VptF7lFN0&*oWidehT9+wK;VBx3|M-c>Xx=?w"
    b"q~bJ87YBnLOX#+NU3j6xQ5aZ1E_HF{HPV;E*>_zWZV7g!*eLhao^n>D$Ofiy=d->R9z_d8H@^ChyXuP$bxb*+k4#@hCfT?XSiu~n"
    b"@q`(!$7vCDA6vaPhF!OQYc=liar_amT(tscoL%rRu1^iPTW;daOKa>sjqtOO^hoq2-I{h1BA`n-<qnc$44NomFP>H(P(GN1*E`Yn"
    b"&a=_w7Dlw-%PN5lD@jOO-Nvof@Zt;F?Kc{FcxG^a(?sskE@pW83+ZvAliBJ6XPJx0KWZ+AzbnOxBCRMigx<r2d<7-6UbEdy6ZC}>"
    b"a%L_Zv;7UlzJ>V&L%Hamx0TR|R3MpX3%c<JUUbjm-E><VuAlZ&PI}2o@jeXA&66eBnl_wTOL6|*G*Jmk;H?Hr_G}igwwnk(iX9eO"
    b"-$9YYp=7n%Y!-@z<ue(Kfz4{?IMdp1?XDNMBW^L7AP3IKq_6MW4N|J`?0@!TJac}K3<crJA=1B%evhw;sS3R2-N*fI?V3Hr`5E-;"
    b"6|In8k^3C)mk~|4&zr4&`{G*1fr+_^ITjC|g%dePpZZc(d}nGDk53{C*p!GY^3~8;#pSWuT1(}X3*;Q5zTJ&R|7Hz^C^wkd0|n?`"
    b"Xz3WhKUZ3#*T{)07u+jsJZ-|@OB*r{Py;%MXrs-1skCEkfN&RU={bTk2n5pyf^jX5=svbKD3gR}RFD*uu*aTeLP$jIicYYBlOX}>"
    b"xNK=4Gz3*(#DZ)sCrV0u#RJ|%x7P0`IL8&fX6IP(uGK9!T7~1pK1q<63lb#x#{h!dizT2{0}s~G2`6-U4GqAH2a{BGP;c&XqZ^54"
    b"&stIISarq;F$2?owGGJK=<`Y^{ZlA2vj$nFG66<*YHqnuP_2{1%JKSKdMD9xGcjbF06giKeCwjuzWb~<E?XFrM0+9#`TceSB#p);"
    b"paOTuU`BTD#u1od_u>zpIo=}V{G~Mpr^>)Y8}>Xo4H%k^Gqwi8aM#1mI~HVadjCBQ(Kjh54iLavL-%BfTcOE7PA>Ann0m6nV15Rv"
    b"-4w_cQ6^)w^!oml%N#^Kn}xhd&oh!xQUC_ePpTqOSKNViOcyRU)&{T;rf0}-b4*GiG1bZ(V{~4`HAgPXR<8X*P9eV^33SN38E*L_"
    b"?>F*xKcIZ=xojijuNpK_p`8xXrKa4@-bDot#|$1XxFHAn;R^VXsU(M^(`dR7Bc{iHm53u$eyT5#*GWCVL(>&YK`8%F*t^?7R3=k*"
    b"?}*43rX<@{w>-?Z>*47Yp5@{(h&YC3tnt%~dL_J^Wp}qdaF*TjN4xl?Y@JChHjE|)nJ9N~O~xfAS{<D+sp1(EXZ}Z7Rl^M`cy%oX"
    b"r-f-u0v^V?w=KtE9WRuli(iy%DFomHb#}&G3RI!(XlAX~Gj+3x8L5PEBa<ZfE`OD`m>sM)@-<Mdm|0E42)Qvg=eX>Ywa;oomBRny"
    b"P#HX?ak*ED&7qoLc>?c$l5bWci|)#V&3?~T!EFTh2uUhcKkZ45x#Kb<v29jE8!6u9hkIsK**{~hl#*+=>R-xf&84rZpWNamfwP8H"
    b"6S%xNLm2MXNWZ8nc{#%lx{@kxFBA%!xfm%7iex+`YcA)G<a;rE>P&s(B#D^eOUg@1#wo|_u_s`Lub{|K#1E?Tl;bzUDeo}X4#ikY"
    b"m*NYG4icNx+Sc$;0aKLGaiq^gujCdUk1?eODrNT^lr$5Lz!X*_v)UxZy$=&I7#eF3U)#k-nmvut(3zG}ZTIRbrP1Y78j8uZEpv;t"
    b"Au3NZ^!OSPYywi5fy&STU)G$m2;sd*GL*=jUcY+u{;qbR-`9F~s*;p1<`2+hHZZrzlo~GKz9N#vGZpCF38h<uUE%dfo-V*G<@p@<"
    b"6$r47DYEUn!c^W=HKIkbkwrMf!n+xsqes75#lNC+pC}hwco&yXSaoK`JA?t^<A@Rw)qg=ZZ8uhi+*QTR2hZmEOxVFGY$C%ego4*N"
    b"w9ugdoM2E5cH~Ao%WOx1Bu7x+rYv7{f*%UlqnF;r7{0el%ND^D;dc~Br<>?=9+i*?xL7K-f*YX{fp(GcJ`N<ZU2#*hA*FLq05ea7"
    b"uiThZPD%Avl^~IF{Xnk6q<S#dZVE3rH*=1c16-V9AZL)Nb7hKenFvg2$z^VVgyXn4F)%?o@4w+oVJRmVg+~~{Kq}N%oPf8SwAUui"
    b"V)M2q-7@L?_IT*C{3S#J^WD`&8K_<iRF_$FcU6~VpnBPe5ASl*o&O`5Ph*<g)LDL8Ir$^)Pkat<@_rb2I(C8}iXa3r7a&GKP(TQV"
    b"Mw)*W@mHbrN7|os9o~#R!U@JN6o)zmHhI+MCawdhiVdCOZbUpb&2N??R+IYz;d~!oYBsj?@*xD?AP6smnmd5yjACKxH-l^H+uE2Q"
    b"4|eRC>Er8xa=gdsxW{>|dr`l^;vDm}Bnv@g2vNZ0Do`DzOs{6Z;)!8=-e%^*hCjuoNapCXd(m3&wr}zpWl-ts*XR&%q9sL8=FEOd"
    b"rRiO-k8h3xiMcc-I31X|1sn2e1C0C$gcQn0gNbfTN2G<Il@CJyWMTWFC*7pU9xq0Jv$t<gqH=;We@!M}kQo?c#%rGzZXsXJrz0}S"
    b"1T#}|2GJ^cp+@(9oC<T(tju1@NR??zU&KO4dKB5`xTv^n6JLo52|?}6Cbz@0=v|r+&KMW7`Goxo)E&*uB@k{|fdMn6;gw*xhYCo("
    b"o2o00*mQ%pyHP$DEa^A%jAC*>2t6wz2;0B6<3BsM_cBuE7-QKlKvd<Y|Eg*y<-9g`I7=J=fO}^K<78KO_Z^vVqNk8sPhfUMn4?iX"
    b"O%R0qLj4yL@FFB!yY~`!w_K7g>$`&M7p>;{Kbmx1wvd_7!1P9wHxDnZrAbjAoZFJbVUVh%O(d|1l6b(kHivpwFS=h~wm#hpevOSo"
    b"_gG#wB6K~-AU&~-)8mHPP@|=zaqq$;(jxFI6#0hxU?=&n5ph`V>Ea;)S#82ZL>v*%1D;E{A(SEn3+;=b%CJh3^0{#M`F_@o3=4t~"
    b"VuD^BU${`Lfl`T!&wH`;!b{Z)ugACv@(<+8{Kn>L6-eUo3(J8rP!`9JS{TTB-NyBue%@|f;q{xBec_%d@_~rcu56f5`=`hCL5dk5"
    b"`z@x_5c%Cr7QRNiJE>)gU;QUSp3`=aG+w>>4r-(?t`ik+4kQ!X0;;!}wVeri_n>Jxi6X8WF`Ek9%Ijqo^+vBakh`5LmULJs&p%8*"
    b"thy54vcn-My1z)*ra&7ZzTmBJT`UaG+nqDfxs|KMvR*hj)hor<X%15I-?|7Gx!@~QO?i%e4Fcl@{3%t++u}*tr9BbYY^*7cSVZ$F"
    b"VbS=Z&}iVAqYauKWKz(P#`K;6$wi|$N;bMKP#2|iC}@~KpQbn7%3E`~VVprW%!u$}yxYTe@OXd}SzJ!&5VaEW&fr<{gRBCTse#Cd"
    b"Cst+5L4oOA<Z<G}!Vu|y9ly>ND#s_<<&U&RnT?C(EZ_~$1{K_fyu!z?Umru^tk$I5D3gulOi_@U%Ur6);+bLdg{>=hmIPeO$g?ak"
    b"dBIT6z-#wt2Ig2ekfk+mzV|wlQNTDRsYQu{Z+28J?2=?4QX2~INH4c$Dg-@~S5$l|U8^QiQ^2><KFF?3HV)5B=v-Sr*-S6EtK#qJ"
    b"$~0wjl*U=?4uo%Zyh*6)Gz<kt(!|@s>?Mv*`(%B$&NOCng3#XpX;zDs<rZ(Y0!@a#Dy=XLS4+h_79n#<6^gvkKK82>O@t$^?PYFY"
    b"uh+n{3nyt&M=Js~xh)~YI)&#Ni;0UhKT5F7vsVV7i^yr|M);AVZzUBffURu3R$!bFt>DLvv49mIVk}ChCxrB3Sq4=U%Mo4B{IN$r"
    b"g$f*>xDjs@!k|RJVS&GE&*Jy4JbGbC!SCu^tfazQwd+jAX6wXRL~0(_t*m{m-}P#ZmU<fnvXdx}sKBaAoCO}lc^AglfDOBRs0U-X"
    b"YO;)RtQGtl>EaM)MJSh!@Ogwr_PQ<txu=1ABVB@}vzzJ|C%nXh@<goHT%eK1U5)H=og=qF;R{A0me_pk)gi84{*!fCaHkI#R^;f`"
    b"aDJYUT&<+?2@991vJ{!_ThXO5!81GGUB0mm1se+)WhE>jOK1c@VQXo|mu_fkIKom2C4;CD98qK?O$Kf3FVPVm`A*a;c0P!PAr;~T"
    b"q9-?^OR=rLlj3JgNHm(5bkNj*Y1*?<*l8l9>WkYzlb&NlIrXaIz841p@|e2viWNRSq;@a+3=RPM#=~>0O(J;ka!`0l@BWOd2kc<x"
    b"dN>saWT8Cw$-H_*4qtm8OGS#QqB#h<h7{AmttB?llYKt8;T*N&7bSkux8&Y+E8($wXUY_yB-8IpTnNOg9TFZW#IpBM@6|eoItZwx"
    b"kK`|O4hUjG2>#;eN=#93a(HIwZ#gyew<^c<>FDxNIlCmc%r?ktGmXS}%wouCf!L>!lt*NKD-ogNq<j{>WK#Gi9xz@iS<XiWHzcL+"
    b";z8{gR5Tc~x?Vj;_)Pdhfzal900IMfQny2MxmJiKhBeOTmaU^6VM-&MxP6lk@DKDVa4$co(&btSpEnaOJYj33XEAMvp;Z$h=Lilp"
    b"tn!c}>v{+3bxyr4Gb6*do1S;3o`?{@Xmy48{a;5+5Gm<DJ;Z>&fN%|J)7Ye6U&wzTI9C7Ff%54uGB?;=yVL5OQ3!b9gd+Pus30d~"
    b"<?ww?xA$aRpEh}mk8BNZGGV{nm?d%KTUc1`NJE(}>ARnq4TgM`c);lh?^AIZTShdJ%H_&I`5=;6M`bplvrG5HQ1DZd1O51;GybXy"
    b"Af->ni%o)k`$#`(dGk(3Es}4S7|+WR?4Q!N>+M@_%ghu)eTb{i(9DeZ<u2*AOH9KU?(`S`Wz-vVmYdn=)?PSaW1T(LOanFr#CtYW"
    b"Uvv<<Qyo8><%kR(GImjsByfyr-#(OPZWX>D9zW{zQx0RimPRxmVT6<RS*nqNNzA~`_bb+sUB=hlv%smzL|R$IyO@{v39j*9B_t%q"
    b"@Z&N(7J%(*&RhDmkD#z!d)EsRe*;zSI_M-6z3zQp?7wK<)m`Kl!+G(@&mweTS7?<}u&#ls!f?Hs(fUftgCqYLY%0w!ipmRT6x;*x"
    b"_6|&ovX5n8p`)lvV**?O%Y|41&3iy%rS%r(w!F}BY%xn*0KI3KE6As1@a`Q8urK#4Zu~rw!$y*Nc=s+ZR|`om9`My_o;TLRm)%SC"
    b"#wGcop?d2LI*++FL9REL$4uggs^O8{Q6jYN;@jB0?%Xzie&ylkkkyCxk3L3e)Zve}`tXoGc(Z5tQqL&yB69hmGnj_XU~-Y+fox95"
    b"6UvUu6p&d@SN3Ky)kc;vS=gAjJ0Q{$W&<8(`<7Egouf)<yREv*Dx!SU#*1~TQHwOVU?ghtbX6B{w|29d$LJ_8{%MMqPiGCQa2{%J"
    b"P?dXL6iJK7kB}=x>MiC(I}7_*xVOvfA$_cqS#J|ArAJhVnsXI95qEgTV&|m%_ATttfFkK|ep1fR9g26qVfZsF{w1uX1ArFP<v|{y"
    b"Htd2PKduyU({G-kZy|XPa>PoSeJX%Y<+EA%yCnA!VagzRE+{LO4^^LvWhlBk&OkI5L^&3FOR!?&@XK2Q@bG}Ch-4JMP(BC76}t<f"
    b"3mIY~Lw-8sP4<S-gHEl`7_Vh7a4w8^q4tHZZjHYL0ypDtp1GU%l=y3|{0^fJh>dSw-K~bC(aNiDsZ`9e@--26@42s_BtfW<!9Ej;"
    b"i6({seYgmbAzlBH-<F1)x@0^KPb<6~#fu48CBrRHvY@b>ApK1fo*@q19$n8@`D3O2VDHvM#I;B3^@@^kOagZ}x^Nvta6&AZm}_iM"
    b"TD#!u9t0|C28{gIvZ7-6?Q&6aNIcy=ddW0Z!6O2^uuX2qygQ-#WOxL4JzLygqe|~qPG$&6ZoYWPq6xaoCJP|hmh$=Z3H-^Y9;hu$"
    b"Bba&_asQRul)5GoM?6RuN0E{fes(R1s9B0K8!9(tu*V(xwfk<Z4}_(JVBe!Q!H{4<{5$MH?k85JV~aEycH=sbRaTGsrc`7mx6jQ}"
    b"v9{c)*SX)<`>ne}ttx#re&Nh__p!AYQH%oYl11ruPDee?8>InRs+7$Z%F5QE`Epmhp>0N7)0@X_0ALR8vBiV;*dnNK`wT9{7=sIz"
    b"d<To}_~$7xI@n_$Iqqkh;y&}RGY(xLD`0-Bl|&Y*csr~(gHUZXKfy?2Zvz$G?-DTBL)B5DWZXc7iSveC2-#DF97iaNBWO>11dK@8"
    b"ZqM~_O3FsQfH%bZBZ~bb?+=7?941*{jSQ~};HIE0kixF?90AwQa@a#ypO1?Ff6W9z^JOo39W&MAeKLo##cumXFPupiR+)^7j%V2="
    b"H>o&HxoY5GvtFZ@6J}u!GB;}H0An+hD~HTZdm^rBBq81fV<@<g%QSIHR*Y!7F$PiOOJwr?XXsS=r)dp6#HB;<{&NPGSPn3G1gF1!"
    b"-MzmHSRG?#J8aPQG08Za7gI(4O!_vC`QmMvX@zE#19_5^&kpB`-0U$xcm_Kn-HA+A-Y{{P2NH+*r-&mQw-wD4y&?xQL?4TT`Wg1q"
    b"7b<*!xq0nJsq;T6HoBW$aCARCv+g(!pk^3en3Vq#%Tzw`+|wg;Bti@?!5em6Hg~7Du3C+|9%jopl*gT`A+MM>0v3f$(Ww*`D?(H;"
    b"eX<(mUTb`C)MSu<?f9G;Lf;5+V_$3%GEZZYnXcRiX;uAIZeH?xs6=@;!AqIFol5(CV^ZmavdPQat-L2Ow?Mg&{3Aie<^V*|8Ks2}"
    b"V7hRe^6n2)O8ybinc%Bu?omyUTZ6){Mz4qwgo0k;vT?D4S16ktdwXGWuh1*<yx#B7rR1U$75NYgFedy%&y@2ueiYFR5f@fd3X5my"
    b"#A>rxU_Ns7rFa(QqQ?5Nue5lUPLS9tQmO??z>}z%v5G?+3?opzj8sjy<{m!zt}Bg~cM_=A?`X>z9oi5jw~-<N-zEmF{p0)DW7bXT"
    b"kRsaro_<8?R6-De@aIl4^+(jOku}1w)vS6L|3$xXHKADzpo2brOA5=-1AT|*1W!0cf2sAvBT+LUxg;!#W)nSr8aJIz?Yb!$CFd@U"
    b"0G%xC8)F4aVw*TqQfv5Z@_-&(SILCo3@s}GRAw&m(u72mpC@`=2uR5@#zSos<M7-OC8JRs6n&{Sl$giZyYiOkVjJ+%^!lf3-$1Xm"
    b"S8F<}JSl62qj91v{{2Enql@0Sto8KX4ZBf6DcEbN$G_FwPyJ}}W&V0%e5#KZr@7-wH&@KPKC0Dg<#G4)C^vtqwVKmPZt+xZT|UvX"
    b"8~j&3t78+BO1D0#)w(&X-#pIca<%4me*69XyjyGLo{s0QAHOV`xze}JkIwdW^J&<<xGaC}UVNE<`SxQ{xvV{Pnw1~jN^}0Dc>Qf$"
    b"yw1%(+Lhy@Vdc~Edu?*lEax7-O`wNH^V{iBcT#R#G`B|=_307z`(;v}f5HDIwZX-9eOi3I&Y7L3^5EjB{P{<@HeMVb(NMdU&t2$u"
    b"{O##8!2DU(=eFQC6uGGVIBMcpYPF}&-Q!7z>YW0BjIH+<gWMPE7QQuexl*}uQRDHCA7RYur&+6Yn)R~T6u&RF&Y)Iz2Hj&PH{Uw7"
    b"X0zP9{8k&o`|bSm(?#b8G*vJDxZW0T0B+d`0(H?O;GQm^qYi#00PFK^w^I2sp<+)t_yfR8F!|GcqJKIPhFSv~;r}mx%wMlhZ?=o4"
    b"8rB6^p)O3qMXlWIY|FLFZ=Ggy()n>Ysa;Nf9R0X>f@!Lke?ZYAm@It%qx-G)xjDi1p}`-W9KMITKd3&uy8J=)sec7N`dyzqeeTeB"
    b"7*2wfes^emh`&1bZ+4nyX?=Pzt~H@gYV)bq-Oj%(;Ljs`y%<2lb)+?zbEE{A^zN}`Tu$xJkL6nBqHdcPQ!6*A9er_NE-yY;YCwt9"
    b"R_Cc^()epnCc!Vh-h7!4E~n0y&F5Nf{>1`fnN(^`Ag{quZgYB3>kKY_0I3~2pKCW4KVWvhI5)NC6O^k!%}TAlEtfhx{^R)<XAE!="
    b"e(Kw&GT~=J9j#&9IV^|&0nM4>JG8&at%01O{q6jzOnpr1Wuz&3-#wmprdDSQ<1>kP>k|_un9zCw$h)LRpD!+nmZ^<aw^9pyKI2@B"
    b"oNc8^<(fmlUIhqjg7f=?aMtkskIooSg!BIdI5Ua1pmF#!Xnrg6Jb%XexC)B{sy`u`sx@7l!jv`{r*rw98m$pd9i0Crjhz<jCGiUA"
    b"A8>jJ^Sp-lF#It*9Zk6ZFN?ttiyqas<)=%c_0QMPCakI3+U0=pi1bEn5q&wi$J0++tlxq8y1+HpWccZQv+||c_)H7A{`AzjL9zm}"
    b"g`pC^sKJ70)`qw+Bmzq??wm8Y7&Irq6zY{5;E!YcuJF%sz4<BkST5hxYPUC+KluHn)ta{ZEyShS{ZYwv3D=d|57Vc+ZVi}HKW{eb"
    b"<u*LLg>ut2^Q1<5`UGnW7}0dn?$&CE0OLci{Jx9q5sH48e*g5Imip(}b-&!g`FlToYSo{RX_f1>UO7kvU*3QCecY&5+5q&V{h=|j"
    b"Z*jf0>#f@|47s+rs7+ek3G`KO*}uQ9w7d5ATC)LAt)6?(f!VILbM+?FueDo^I#jH+Yb_d|Ifbbhx2c;JuCGb$w$<pCVf-)>&~+y8"
    b"u2q|q`^|4h4IF=K+RA-L*TQY>w$VKL(7IJ1txvvRC_k|}z*pvG@H4q>d#@$myKTV#-AVfhD%@VwZY!d$jpGvUza!3p)(|9q4`{f6"
    b"-}t^&zwLLYNFTW0-4fAtp`Ch@hz`g5`v*x9^$LA!A#61p`mMF0t<MNU4g0g&7S0v?!M>2zTkq?)ojSB#1Dry)AMibn3I0W-VEc$I"
    b"6YJL-xA&I-OP8v*kGTKa`}1b`9ww_*`_^tC)wid&SP$Rd0MPfXZ)GG(eAaJUZA1mMS?<HSzePA2SQp`&z*sDs;BPdMkK_2;_ZQF!"
    b"))#O=|1?^}g>_z=<ZIuMt|sl9$x{R0x4ADUUSmqfse$>2Cr9uH+ovw5ok_d(p-%G$c;xnh6z|3O8bIf;chrFYmaX@M$XjUqwtdd+"
    b"UkI3hzG}DU^)}5_cXBJ|>WJE5_*(QG7B#fdXSizL&!>RD`fUs7>mHtA#ab8U3H}rK1^napCe^Pgn{5BR_;S&>{akC@d~eln2>wf$"
    b"s>{hFH$~79!&gXFLj)M+=%{x2T${jN3&Vk>U<`Y$yXUJ~{pLFscn_eqo_}Aj-&YX6yY>5<&+GS{TUvh~`X7<~w4OhG1LzmPN;<G+"
    b"dX2$%pr7aa=`G<7mm<y!f_C@b=uF?Av@R$0{QR<6X?1}Yw5;#T%kq5-=J)dAgY~&_m2YGFOW*~716*p7{s0}{%k$;15BR%$f7N%E"
    b"Pq=>XO~CIZpz5Z5*V?peFn-`qEyOBJb#vNT1OI?dYwv&WeShD*b=t^(+P!kSUN6^Lca7Wm)ew+g`*!{w$pXJdeX4(Zk$T~iW-%|3"
    b"BI{-cCuJemM@qe^7lz}Qt2O!Q_zI-(aJHB)S3uFGL(0mwqG1P5D|<1)@)Ho}F(Gx&%&ahs6CM3$=IoiyKS&X$gH6hEVaUsSS0)q^"
    b"_Yp5JW)VGJvBKp|{|*{cLvpk3eaG0&WcIwAx-q!W0N-znb;;!EzmDexg?Gz<UB&RRT+Y)N2qNq-BIrc9Cl%hMmGo;V8A%GygEo|q"
    b"DF+&-N6VEtw(!hukm#QL=b}{1V<6^#E{ey;|G7x09Yc*QWi@m#Q(KZNstt!M-=7HoGDeody9S%_7%wrjS93$gw76I4dP!@buLqoG"
    b"*@-xS5nftcf$xDW=3fE4uS$Oo4#jVKIL72<h&s<$MK88kD6KtHq)b)g!@DFF$9szksh6cxI`|Y1^toAko7QZ)#zek6PQ5%$y{fzt"
    b"?Yhq^;yHChby4-lJF+~(lzRCEB@#7<X%3uXuiCVPpZrcz>14ruLe3`<uCx@$L`?t;bRpJDEyCdpP07|`<F^RYCAzRk<_izTLNN6W"
    b"^#h9zi459*RVq@V(BZ4X2^}Y6^>BAnbu!5Jh}sByNo@0oTmi+AmMm1*ayJyGv?&+YcxQI_s;%d|fJ<N=OFf55QMfwvgF(8*;&J*k"
    b"PX@xIM=zACPN48*fjj5o{3kl{c&G$0S7KaB$lIRt)VMtFVK{wNIZB>phR>;J&k<^UyT5h(*qGjl?<Ym0J+!(dTYdCtDt<VenXrN`"
    b"a|<!vLLP>iE)*&$H%AjP!~vd$qu0S?g=uzUTP0hUf)SdK9dP6485h@c{%H8j^LO+;JbUT~z<tI@?L2bJXNn33267fn;E@0-NZlR)"
    b"Abz$;{96EW%cOYpJxquZfNr-E&@DMjl<+2ng8;=3Y$$li+^gjCGc3CN(Kf;@JyeHS>jP9hgFi>5uWo*E_ZD8cf$+w0B&wh-i*{H}"
    b"Y+()X?r!f2;2y}tnUC5l-ZVL*{40*kBPx->#VOb&VFw<qj3?*CFY?Ak*J4R`k=eA9hO&tI@_{aG%rivC$JrMY6o^?JrzR$yaMYwm"
    b"4g+D3?{LPkMkeg(7P*<s&BZ2_<+P}{dvK5WY_TL{hSg?)7U(n0yTr-82BGu%1EyJ7TLeBlTiTfGf$y_u+I-a-;t>FM53WUyQBF8&"
    b"uUxETFyz{wB!kA1eF5F*9}BPbR;S)-Hd{@-uGj~Y?sWgHMT#?tymzG7{2PCJDLVf4Z)^Gj<?QoEd^31z&~K$1kfHHa?K^31Mty3x"
    b"E+)3osM|LelP9A!wQnz`pN;dnZCp$zXh9nOhU#z&H0bM|`5SgsuZ%jg6VNQ)-&}5wzI^+b8`j#-wM%t0_10zib!m~?R8Vc|wQkSP"
    b">(1?YyLLZ0`7~@Uow0NB$!sof$7}f4x~<*JdPn(f?bGX8zGi&<{qu(!lq=Oi0d1e0E>15#&el)nu=Z)TP`deE9$x;ach0w8+TX6a"
    b"V`pq^mtUSbi|J8m`K5fb*d7&Lf9zdeweQEDpYrF6anJm`ef{mSg}<N9&nI@1%1yD{m&-1JR2i?^CllXj+S992Yu%`W7Wgz7jlT7+"
    b"&tH#^8k3vZ0>HdH1!$YYdGr0#edoS+Vb%Lrjk?pnJHETGeX#F3TL7tEdm7%BKV8jD7;XK1>k{a$ch{;b-AwG-d2iU-lm^4)M`-eQ"
    b"8~?rR&WGQ7AQle>AMZauO)oFMmq(Yi;~${ZerinGqMWg~`dpcu*K0S6-qZHm>zn)5<mB^Zvv+g(`tkKz>E_#0>Ct)p+sE3sAt*ns"
    b"yZY1k37WF%<N0;%WO&(p-<|hv8+XV3``X72%+=Gdb0_}2Y;Df1^5SxOKO8<63m+#o==K-gR{i#=-s)d<ly2%ydH!tu-t5@7%a5O~"
    b"Z|aljw`Q%=&JTZYzR!0$pG)In<Dy%5eQN>YI@cTf_Q(Ir-n%s`i?oS?_x&r@^i5T5zg>djsVDj(lQRkk0ty{FDijqIJgnsbbpQEz"
    b"o<v=^s=n@?h?$F-D5L6iB_z-Jm?TJh5iy1J-chYnUPRkl;;2n`ectwF`yI5mZq!QFLENpOxlxO^2pJTvqKRRDm+q{4UXX5@?97ue"
    b"YZ0jjnLlad?w4wwoK|5E98*hf&dpG>ES3zx9A)9{mUD)xA6KHAN)oxPB=I(!)zC<?wI#if$fk+ZnsO0BJ&}&Y@D$yJT+>YB9IOoz"
    b"X5PdlK?=IG+)`16mOX21=Bm4hT{>zthXLq}njmvd<;0O~oQhiwO`+_qAqvdj+dzdZ_U78x!MWsjTkRyGWSpE)*dEV7aA}z&l3qAg"
    b";_G*=<%{IDmL=87gaQOLZzY3eLoyu4BL3=57qlJ)Iw8MJN6<M7E6x#zihVlFZ*-xKPtK({aszXvN=D*Xezw}U9YX<~?3|GyI+?ZY"
    b"H)1kA#EtS`XvQJjqzhXO3NpV*U$SyClo}e#-5>RAbpsG^sU2;5pOeecQ3$6pLHL>>3z_2)Ulu`NpJ~xH%)|5;lx;P+tuzt*rYuga"
    b"^s5_u9p}fOHEwhqx?Natog3ek)e_WtQYRZnSG4iLFA4fj5I0iz_F|5?<~djfHvyu9b31m+R6F^hw`|7atXQ?1yYX?5jF!>i0R9!K"
    b"+-N@A%eGiUlXgsvh@gYSx5zD0q>-%*5@V};g(SJn6iKz!f#Yn4#23%Oia!`IUzW<N5bQBfC6?Np%Hzl_t@fZ8Y$XVrg1=<nH8h+*"
    b"=Yy8%@x{c$b(&z&z;AiISmC!GRo{-cSVCA`$olP`OLmY`e;K#kZKU503Q47<WvX5p1}>QlUs9>Zw3>i&KfcpzDC#%RjUIq8@9uo;"
    b"i%oax4VwP=5Xx~8p{oweBElu>Brf5)H1U<q*D&zRDUxK!MXV6_Zq(3dvTbadv!*C#%fy))pk|or(+ux69QSEfKpsi&#&h082LF)n"
    b"3IoMZ`L1wMfTRq<=WaAu_w|X}qBPvqb&~*tS+O8wH<rpmL>H5&Bl|bU+!LT|(*h00zNGhk3@|(qO%fHNLYrzc@z<sMyiS5}=@7{U"
    b"vgE>4NU*INv|?uH{X`7U=ceFm<zjty@1`<vhD-Nu1p~*}c80(aMrI<D)L94Da!)mR>h>DJK7sJ+AKFq37F+1US&~U$4tF{XeD{ZL"
    b"_OfCY?w#ID8=M?d6`AF@7JQrKjX|!-M?Wqmd4K{XzSh)lq6=JY5{GOJDw9YcBGJtZ(ywI5GFYfcp;oBpo5G=cTp$ba&eRcQJ-ny="
    b"B?-AZgb-7uR{_lc1cABURA^DnHwSBlNLElf;yqu3KwDFusLf*E?4<HE&)ZXfQ%3`!IIvf$&lZ_5Rr;x^q|1|9Tn0{Gy0sO^@hBK+"
    b"$>-5@rX-+dxroT}Xe;hI@n{$<^<vCXbaCl(;((z+ZJ@Ya+pfp7hCtnkOj%AZ##-J~J$fP{Ox<o*>x)^eXXJvexYA~e&sj1E_gGHo"
    b"<$l&Xj8(T#j?v8w`9@bNPcfatb&%yR$zc9g3$RNTc*(RZC|(k<OU{o=EOyBQ^q9@-RP!cmUK)!yPhP^jK9I1(dD5(xjO%D<F@j6%"
    b"xYOuDj%NX6pNvc}PQ7h_z(6OOyxxuVX$<}pi)Jy)$reH;)@Q|1UWNQ}8!LF-OqS3>4Vt(XxNzgmZ>Tj(9o16=pSHqAn_l}wE>{ZC"
    b"rsGyPpiyaRv<Z$r+gY=)CF0GHa~X?7v=ds0Z3S;U_^~%Q&6=4rzte_K!j`9zL#rMIBnWf4?Ta9D4JxG>Nyt_{$0X^;doWsYfS`b@"
    b"jeHRkqm*Q46&KfCTZHR&D<9H3lq#d@y6h5@#-gvd4SU&H7g7yP35NQhPV5xY@hn(c=|F|kB;%8?YLlHc9TYb&E!Tx!^m0Owdl|}("
    b"SiBr#oVSMT+9sn<O)u{}(XCnO5Cx@B*G*Tvr*KKgKc_Bms^&U!;P!0oT!0@nVo@%Z5aVpkDC~O)W5UNdS=dU)(Fbm?8zkI1AQLk>"
    b"gCC{+3f@}*<<AZeDvwBI|F5WQGb%d{s-2!r!de3^JrHO&EiA3$$Xli9lZ0R9#BFPGJDw6UtJlyp95U>B(N_qyr?gOLvN0Fn-4I5{"
    b"kg6KgEn7{wxo%5>qRkh5mMolPVVzs~KDn*6el*@gWxO3-*M-FtU?zj2`(|lSD`!9*SBz&6X(fIWQ#y?XN@`MQ0?KW7As$X%x!vko"
    b"5H^?#S_P<n#sxwW9k={+oD3FwLdITNs8YF%seKY8z8k;Q(EatEMB~<A-}mCCx#p7jy|W8R6Y9q8y*JMa5YVtYliTaI)@vCVaJ4RV"
    b"?VK#FE#JZpz)OYol)0v^$k*^|Lvujg59_)iV_glxewS18y$m3E!I~mh!6c>$Z|uohwfkY~Mo%p};bt0H?d+^Mx~&_!au2&w5XSVF"
    b"=#n#tY1W+aT5r5LL46mj-f98sJd}dZm=cb0#Sb7s(#1GGCA2}g*4REf65o$W)?Bo-j;_k>@tsg8FWUVU?TvR)B1PNnxP1iB{AWz;"
    b"b0P6UHNS>t-P6@LY)0F}o<#*+QINHL4yCjN7Zt!|$yn_`O<gAAnG0N&P_YaXRy;LPfP`1aH|&c#U@nQYp@ZGn%$7I&uA!NOY-zYo"
    b"#^;Sxa=uLZAy28Pr44bpxwnQ{vUaz{SPdMfTS$hs4i77OR>!0t<&?CBK@u&uhq1PFCd<u0(73SQXdf&M^4PZC;x?e7@R!FZwZT&4"
    b"t$1BrWZsq>cg*Up0NMpG=9bjR_Xpu?--ALH%%)AYJu%DXmJ22OAcb@)j5Vd0xI*t!L*pmXSG~W<%H@nWhDNw}PgT>T<-v>FF|mqu"
    b")@*aL?sV!Y8<VcX#yuK9IU%eRfmoVV*lmboR2IBj^Zuo?<I>j<Q=>o>70UIxLA!~f=%>lVIq;HPIyq78MVy9Gnfp>!Ku6IT-};Go"
    b"&ki~<?@$4WhHRGe9Z`1nsj-+ab4bSNHVIVf_>rsoics20lkUYgZYCOu4CRo7&~!^pDE**=nvT&prJj}X1$4g$q%MYDPf^Ipp>7h$"
    b"Ung<mhP)JZEM7Sq>fX1dauG_Iu;81$)-ddk>k(QpOwRyn^L<DTnSJk^O=6uUcMAwVb!G~&b{5E*9}9uXWxhg>vY0yl<@T8a)vZ?J"
    b"upgd_MZejBT07})XtM=eu6IN=>vb9_L<oWF;uiKnjfM(3nh{~F8i_fl9Rd6#)~Ev94dyb77Ks&XJN7gsbVIwUcxre%D0v`~horc2"
    b"Q@CCufNC9{clFTO8}B;_0ThACTy%$JJGr@~_GLjXDrVfQ5f*LQyf-0Av?b^=`dP>lxRJSjIWVS*c@cx$8)bRu-@C>%Fq@ko_3BGQ"
    b"r#$kxK1{XNH<&s*WTD*ZL~>xA;&utWq%(o6iA@D*+^rCTymcodl`k^=p6fa(LSf_Ds;&6mR?%mlayIeevojVt{kjQsp{|0m!Xsp="
    b"QGYHunIoAc$X4T6xRhFU0EUZRFMTaqo}XG!;OcjUk4d>`-19snw@~l~>u^l{v2l)gCG6i7Vj9w$rTIHDvV&70Zk!&(vVvSn74kBu"
    b"+v(Xs;7G>S#byI~_Lb?KFQ2NrvXZlXgkJPhRgbZf-pyHu(1C)j)O~O~Pi0p>k<WU!CdEiCb&sZk-4fWoOi!b0Uu+6i3Ei>*#SrOJ"
    b"7phU}c-Q{0*{zPV`O53K-Q-CI{>R{nitD~v8g-nMOq<15Gjiq0f_xsFw&LhSKk3xnbU~nC#1%;BQJclRsk8IoSDaKRDmxFyz2<b2"
    b"x`uqnMA5BCucN7`aY{sWZ(617;(D5>Sb{;aR-h0A1=e?6SEkSyrt)M&65sz!B_8G(?zl7+nH2mO+_d8~>DI+@X;_6J*L9PL7BUD{"
    b"pOR?WoW*_#pi~Bmno33r^(HRl)LSX8$19&+LvkGls!^ya1VzsJz9J5@cEb5SVe@Tj36^5KuXWNnku<OG(Ypgwt|WKkkg(sJ5eViA"
    b"!S0KJEXch(!v?Wo?8Z5S(RA$)7Laao8%P?sPS%Ebj->NS&ufcdIdyIh8N{dnI|31?#0U(DxWpQ`-zc_Ur0;Q}+kxQEL5kCTjXJA)"
    b"dUgSY*OFRllVTSq%Px>m$fD`=9Wix_g{l|YTPIC5I`^km)UmatAZ`i76utCHLOvBny)%O1YE}{{Yo0PnvAdHCD665ph19;4$1*t-"
    b"YD(-}i~KoteK6ZI*^;$fuLXKMajfK1xqB_qhepnEhHND%!Ih-V$T3dBXR2fa5R6Ax#N2sP!)=-NfZmTtTH28ONh4?dPYe1Zqj02h"
    b"8-s;T>S)G?JWKuf&g-F=367korUccb73qO8_WfHaeTmkIq*kavlkOL!kojydl~LUe882-Cj|UEEa`&taMh=z-^+RBGtf20m1S0g>"
    b"9|H)746<Iv`!cI=959Oskp$1CXkj<}28;AbdA1>vcc;$8MQ*H5zZ3#Z&*omLd-I|1Ze=J-M1S(;H=nkY60%LsXlcu>JP64Z`W5OB"
    b"JA>*{lD^167;$9e_ecgtU82zjTlpG0rg!m{u|Lileoz@R1nW{!hMw&$7k<6>l>Mn|3uDE_?#m_iCrqI}v4OipI>`5=A25F~Nq4Yu"
    b"{oVm}1m`W!W`3l3cIq;h%sQ0-{X}%LUJCQ-e&Z3teh36SAu_u|1zk^EbDfNvam|jdWDRJ>AsU=fkP$I@p2`Htdn%G<%E<L4>wslC"
    b"O)*!Qxx8DNE{r(>&32z&6!*?6*TZy6n=)B=d4^mhB&4oBR-lghEOcKUos6XkwFAkf9vu)>3ZaE?Ep9-XAjnw*1ntufTRuu_XiTu6"
    b"u^$+wWB6Gv-CXcuxtJvq8nrW2E}q;03sR&~ZD%<VgE8hOm6F55f1HJ*pM>3=<XTZRm<0WeLNiiBV-#dXKTV|%EmCv{30rv*P3_=_"
    b"*5<&BdP}e9f(uH9rp7r$yphpR_p&}Aik$e4cLaM*`hFYwBP}JqXStxf<C|`lV9eu_ekm-jkz`XS8+{oB!Mi02qM^`+J%>^aWbLRd"
    b"hJmGVWaf?!D1}+a+8c6`OPhxj9ErKO!C!ZBeQ5}@Ts^fN>ZxtmxUdv994f>Q+3{YJj!zy-T^@v8nZAyT<1a|~Sw>hs`e|t}MR$~I"
    b"Uv8XzSKbxFPnm%hM<Rf}U^1Z2qyl+@EU7k*73z5nH5q>aDNt@~9Nnm{CxKe`8_a%^Ocy}SXD++ONqlm*DH25;9V+g!Vn#@^U?7hb"
    b"H@npN&YoZ0)qgj8j=B-cj>AWyCjQ)`F;N&OvJiVs>3XPgy|-LD<8Oh{>*4+oB+P#vuSe*nc-<%OGJOeBZLI%OK_W;Lq~2ImWytug"
    b"JgK4Slg8?B@F(ujAW2qn@ubE?RC*)!UF{e_a}H(5t{@9p7rJ}ifL3cTm&zM-Z-)t@#<6nit)Mdy6$&+V-2^U^dkKC17CYkGs%aK8"
    b"o_tv|9!kFD(igGulgdyr`B?zzfMeyy+@w&2QY<r;5MrsRT9vUY%EoI%C9QN+*9}uYy>eZHfTf5yP7XAcorS2MAaPIe9-4c0BYWmL"
    b"(sElR2?fiFh|toV$W16WI3nf>!EyxhiQz+S3g>HR0_X`{N5;xTCQ_huAjP|`Lrj0Bj6+tTh^}Ek9`I8VxA=sgLaT*UrI;p@PZ`S*"
    b"G>?WimE1WiPZDa$FmEQm)dJ|%lQfz71L*r%RxF4+utF>7U~*U!`4B1=j1@Ls5jg}>0v|#84xOtsMikW;^qK*RfQ8+9=p@jcMI4~0"
    b"PU&RIBZ?G321Gf8s)8uk*oRgSQ8*5T#9SbXPef6T6B;5HenwoD;_4APagmGaR6_hSqHyt!;Q~>}9TXglnc$c}CNi}b!PCExTM4Sq"
    b"0pxz3V%6y|=U~U{G0o8ir&d+Lr)rJ`E44dVr$M&{7R1VLR^SefxWe0Cn9S&7D0ZvzUVp?u=_-tx0yqOZe>(grru7<h-T3xm@#WnO"
    b"aXmN~gt;D6IxHGcu*?Q+4tUw6CudV^KIOHy@|H8`aTAX|EzzCy>e;j5siNyZyXwgkSBH)|BNpE1T`u;II*hvVvedve+tesP2abG~"
    b"EPp_7#TTEEnRsb`?U8=mCZC^>L{7`H1Nlnw@AU#ok8x>RDtqg4<FAfA)pQ2MuwC{unhEQ+)f#WpLL9i_9CAMgWqs?A4B|ams!ih0"
    b"mew@iC)|ABcWte__Pu2<9;@-naEqXBX`yg!K^9cVeA7Pn9T`E7?>3(n#GtQ;E7S1;V%5}yHcr~^8eSI?yK?0?e&ffMyBe2yQwUsV"
    b"YRPSg27_HQE7o<Pku5G!kMbz8l{DZL_wzHDPa%AUv*Usni8su(uz(WS4)$U)^-^v*`aG^or<La}>ad!ZOfE{E2{UCgZnbq+-rU5`"
    b"x_eUJS8tnzirKFZF$wcY*Rb-`c~qnR3{oCc>A3L7TBZer)8-c|l9t58<j_4}eFjYjc5RKXV^p%*ny<&S2oDk04K3L!<VJywUt^0a"
    b"Qfhksl-zy@{<6-Rce5=JqSEGc(F*%sDlF!w`veLQQynCvTO4+y)S1u{bb`sH3(d-V_9RpoYZmnV*jsJ~4d{?9-hxVJAjCwCZLj0_"
    b"BGkn*LUpYba^3)fzZkE)PUu&yR7V}{aGvj10jGgnsc+d63evD_a};C`MUWPhSjeuiGhTNvITXto9G_Jk030`)tJ?8B9{2J1u(^a9"
    b"Jjd1ak`o&FdxWM1@zQCmjWG*~&G?Wl4Je{Cp)=Yy4>_xe>8*#A%axxSN*wMDY-9C`lqkdUJsfLgAsU;Gwq-hVP-kL&5wc~0ccYp~"
    b"Gc0h5OH|D5yZ{!~>2b1wu`a<T1dosTQ`P6t3zQjyDTY%W!Y09SZvZhaB#mAJDqX55Z?%AQy&o-}cVyRHHH*c-N+Y0_PQR{#(HK4~"
    b"&C1$AKwPv$Y0O2Y42^IH=S%&PZk+wG>3Sl?np^78#BL^SVV&2|40J^?5tP~-qtQ|+V4&_$*xD5e8w9~X-uo@q2_RSZs(W)7SN&Vn"
    b"C=%}&sjNYiTY^=u1&)Iy-cwVT&@;NTb$Gf%zpsaAl+Dz@ZtNtLQ4G;xBDcyt1;4tsK^G}O<3*IxwO!yc>ym@on+yslL!h}l6w=!r"
    b"kHc8Yi36Q)tm=muT2kU<-ozOhGVuep(6a4cS*xU@YuZhj>CmfmRgM&8u$USV2Ti*WYw=_uo_LQZo6%boI6>W|E7grGV()3u&M`8("
    b"d@fQ>m1H5(h%gRlLAUA37dOs&yX&tTA_gQUC@su0YO|eWbA?{)X?`uJyD*3jd8+O=GFCEpcQsJ%i-9XcaddFVb9qRqFAtdx!R4W("
    b"-Agv<s+nw?Hrpj+I;xmJ8G^<S1u#@Z(zS0i-qxX8zS5vre>I*RbwWU`>kfGsCxuIJu`5QSh5{FiwPY4`6~yNC?gtT?$5;?pBHyDx"
    b"7evIWwO(~f4T}}9SWTXWirdJuurb7??{JWa?Wm=Tm>l-4@!(uSDucj88^(4+;)x}IplK<Q?o7s8MUb)M0=H+4<s3H!)VXQInocbR"
    b"BFXma>J|6-290w9d8|EX9z;~DsE+&RLRh+zDW{1Z(a}nSgdRGDodZa3Id;aY=n@viHws+9tf6V&>`P}%c(-L8)8aF9S}kcDp0`ww"
    b"hrU0*)7TMbcx#nga<UL;L<07bNjF~&$U(E)X`z#yY<kQ4y6=R8V`OY4Xe?zxf4hsD7EmndUb2ZB(y{NA)xEJ?8AK<>oqm(r(xsX7"
    b"2Ho%5;I2I@!SW_aES^ztMk<ATrr|f_FE1)%vNOkZ-GDL1&#6N{=<GUM38{;2)l|W5&J%7WlW4Cc-8Itzw8e}B0Le&$GG*dEZm}Nh"
    b"*oMx6ZKA26**~_4n1!bhjq`QfiP8oGz|P=kst$?LC^c30uvgrLrSgt(#F&?^@~bnV{WBMjanB&VId{4SzrrNJt)?<`<n<M(uecQ!"
    b"qL(I%&u|L4{WLd9e|is^zIbY`_hgf6Cw>u-U7kZCR=VDJ)+vmuV^D!Q5TQ%5|4CAM_+lj0(7aKn&=xL;7}Z`5k7h(=s1NfYqIS=|"
    b"_$o&@QY^>2rW9)_L=CkR4uBG}sj${IJ7tIS-eTH(RQk_Lr6OMCd(vOddJSbKOk>t{(ZdBwzS!(8`c|>RoAwKBlbV_WWl7p!4Z~@K"
    b"qyiULw*JgW*65|ac#owZx4sI~MH&@8+rzYhm{u0|<F)&#K0(mK{TqZuzdjEjASTFA&0{QlL7>wC$<$AeCNn`uqIySwQ-zQThOcuq"
    b"H_U13Xlcp>Fmn}<d09uL(0vMim4AlhpOBKjmFiQ){j#UWgg&T?)NPGAQ=LdI2NjFIx}`hoI4GiJBpfukSZeLjC)>G|mZbuvp@f?P"
    b"G&vj6-sfy9TgN&#-?Ch)vL8<zOQD5`ml~ox71IWE&_bbg^&!b)+3i4e>H2dob*A=hG1&Sf6u))T`{qWX%Nm-QJUg~JskE2Z^eo`U"
    b"))i2-zLjw^$DJw`50y*HoDGTtTWvQ^j(XE^<te1Dn(qh~PWzW?6PZs0^>kdt4rF7@Pc<}N>=1A<-2JfO@5T0L#Qh>8H+N{rKIRcc"
    b"0asnf<XlQ}x%7#&#0TWMxd&MiYiUkV$B<t@7jBZRCN9(vq#xlMxa$U;I%Hn#{i)nuv?O+qnQjMtUmPEN>OyS{*^#$=MYT9+rKDky"
    b"Au2o1@&0Dl>jpheay-|NAbZ|B;Goo*EKw@BWKq}6Z6q2e$chH5rE%4QcBal}YUevFGiK9#7eiQ0-Iyl*)vnjFqk&U+v=7xY6iMXE"
    b")}X_d_(@C&AH#Wb+Hq1WW8R9}LYCZOeGSWIPIu^<GmSWw)@gLMs_m<D@GCw<5NoZsGu@68A&8(Xh!k|!m$3ZGsmiXK;dLooCpUZ<"
    b"ud4@}If7X30Yuz!bct`o%nW!ALCo3&ydB!ud)n|tcKo)!7{^$0-B=9EJ@h?*f`jhuFrHCBL9clIU+jVEG3wGrg9+k<TirhAP=?1E"
    b"+1bXiz#CZDSvPUDa4?@Pju8}H$4j5h?@p&|=Snh|<-JS3N%(Nr0}CaW!JBU8^O-Jm+o)EUs`NH?#6v#WTw<bkZja;B9F9-Vg>;NU"
    b"AZgXzZoiP~sl-ob7roPZ%nR`P*>hff<rXeUM%d=UB@SF7sBLn|bJDk!UI!Y*RezhPD4-Qb5`Hfi@&0-@HKBkAejp8q;QwBMd%S1l"
    b"*Lu8U`#csHis>lUXo3w(?2OObCF|1r(1nMw;rNlRN?%Sn`KliuI{rc@roSQiGFGLYt;XY+z<28VZ+GukjbhY+x*M8AS~v}k7UB4~"
    b"l3Zuq7ok2snT<t~$F2)WA2M=-9~;{E7>7>Bg7Q;k1)Y7Ct|z+@K?n-m$O_V;YF6vrMo+r#h%r<BskdCm<6e(kcY2_Vpol&V8?!?W"
    b"rsDM+I6ltOsgdMMz7hJk4<5SpwUAV#1caM$bk#^^jgUXs_J|HheXXvLrX}Z2Rr<a1VfT9CHES9Q<3@zeAA?&H5>bcKz=R-ZO|@3}"
    b"*Z~+hRGb_{m+ia|wB7-`dMJU8O1)|di))+e0i4p>(iaE>g3>{5h+(#B8-+tK4t61$3#~2R+*vZj!K*-<B}idCpnJAx)3+PWwb{l!"
    b"bQx{x6SrY#VZ*E67$9mhX*Rmuv}I_!u-_<lO<=q$xi^Q7Poi>vZf=6aGX=qRZupo(uibxaVAIDj<36tz1PXF#6jEn#E#zi>yZuw9"
    b">%k_!-pm~(piZqJ5-iA;Ji8wkI|uDjU(WDnhh9M)rJ>~WX`r}ATPb4`x{ukuSCB$Uz-jvAtp>a_oN+V!ERvC~EgFmqK?t?}rAfAp"
    b"IKaJd2GO?LVqNsQ<l0Mj&D>vZyO(uq0WI}_?U<!oDG5m;m<sNYjiDu{*G2Pf&B4T*P*9&sTP0aEB7CacFx8mY_w*DIwr|(K9Tk0V"
    b"c@3#7_%JrbjEMJTjC<ltsAR`&FrRyXd)}J!8yVRev=H?qGib)x$ONohEbOh+oHc~@U23ZM!U!;jLxW3hD}}JF^u<;m%AlJ?S#84;"
    b"*)m56ncJc!xHfQsPrLMi6xDoN<Mt*V<%t*;TPPQ84ZDuv6*tTJl<4LjjBTr5WZ=qy9Ja#e<|TuZNys^hshhcj%k4(9pY%gUs`0p9"
    b"5H|IFB2CfU5ZsqbWOj!NsFwOf#T7_3D<*`dcq3=-ks~2tOS;n(YQk&RBL$&hqbJeP@($N~$|eNkw<PXvs>=jO0bSL@GVbFwu)Pu`"
    b"Ba<oAfKyQ8C+CP#32GENy4qxq2ep_nXN{$X`*yWv*Xsx|0W(-P*-k#-iZ%ywu_$QE`Wz(5TLF+P20)caj^jJUP3oTnWi5fgwhnG("
    b"Je!bs7Ao#W<{XNky2;I^NE*ehk>BStcHU?TaxqUJLCx!%ITPI*B(a>_LJb6_xdpShe%Mdc3Y5MzEE%XK>%kWU7@4qf)_`tshg?B<"
    b"dI8;bzHokv7VdUW!WDLybrWD4m#yvQE7XCjfbMLPC&%q(7!E-IgsQe&CI=KKfuN`|<85BNyohOr+fpY?w_Ya+!MLZbMuck<P!fIm"
    b"b=_pR*s?R7bFyit1T6}vWPSrBzC6*hCX7|vq$LPw;1F2|WiZzHARS7EAd^!u@g2!j^8^GuSQ5|-ST!~{>v|2iF&CdGOWFXcFGnWZ"
    b"tQkVfY|9i}tW(4Z3P41)H+CpsCls7Ypf`5jSu~|}r-S44+E<zopk~v?`>q$ADBJnSKUr<?6T=P++<qF)W+!2q6Wz`!+ga`traQyL"
    b"cV9p&4dJu!Tx`o^0&2IKd~$P8x2g-3EVSw5EI9S-383XtkG(+=%VAlWL4Vw5E}7f{N~o=XXKzO)djGa0HoIdh83$k%>O~Skm%(<%"
    b"hRjU*psPMOgW<g0?}i|cTjLc%^zF!Ipxnya>DEnrHMuP@8tjN8qb}I;db2S;46X&Dg85!a*jfa+)3M7?^+I!>fN|GXP?Tnaa6a1o"
    b"=}E-{wW>fq8C@Qz!EXvj+T#mn$Sr!HRvBu7^H)|(SNPDB4CjH%_caF>%7YG*^{5S?We^zT4ZNKMvT8M)c9TQ3>tT_oA_c#=(JeTz"
    b"4rZeP>O+AK3^=$)bkuGh?FmU#k4tnK@^AN4#Vy1vS@eX&fS5L+P{FDPG-f~rSrWN8fyLr#RU^3#DGALT-szyn06@ng_?1d;RXEL>"
    b">rJy`&#>a*i?{u}A>Z5Ss_oFt&>J*HjjRJM7me9e3If7M9BIld2#pm22{bIk%pp>5hhP?RGuC9=G-)$LGfIGKG@~GO<a$gC!T|3="
    b"t_P_ZP&gGhI2PA~l{uwrcBw2BI;1Ic??CF)k~IfZ??FH>s-cC(R0v9e{4-sW(;aF8u%{ZDGd_I@evS7|-!FymXN-ATq}xs6+ga1s"
    b"fNPODUGOU`J2qv-6@?h+J6Ur$t8^nX(z1bGuhYoX6lwWLRi&Uw$8kG_ApeS4(61tum=&|;6a&wMx*KocV%8+k6{7J%>N~;pgRcyX"
    b"Tgy4HSpCg!Ox#Ni#wtL<O<+F8B!xw0*@L7@vtmwY3nMY^`z2afZdw3J<ul?%Nk}o!3_>%<7abXWjER9mHfAOO>Uyv_%cO%Z;;}82"
    b"u2^cTCup!Zyqn@=uLLb%QlRTEFpC7aOb8qIAu=;Fq0L)X1k6m{?>}sZqnE`DX_GuG1_KZFOarvALN1|<aG^Y}az7Nms~H&Y1a*mi"
    b"!kppw2ux>m>GJK_9=lnzJ1xmLVT=O5@F1xB%y`#Xfsxq8#Y}JD#8AHpN{4|G@0LZ#NtkdL6BWX;=9$f}5;%Ltr-p{*^2wh94U2Jl"
    b"E{pn2q9E%F_XsosM-=X0ZXAc@8z5~#iGzV>=q0HRfo4UCJr;#)QNIgGJ1#K`cZO79O^ghq@scST@8$<;lSS%>E{8O}F)5JSoWlGS"
    b"g@jKbTtkHfK4jKQbu26B#Q^~<T8?Vjd;&Ex3BkCD41q`;;G>bkBOESlFjm6OFA98T6<S!8B$%0C(nu<cLsIIxA?7Y|wC$A4x@er`"
    b"aombHX`3XAuH2dJQSAd?#@$~S!!(C&-Y~W)!KcM$4mrG`@=-T!s1<M@echmMcPLcrcJBk_=H(gm6O^@s;SxwmW*m}IKqMbv>btVq"
    b"f#UO8C74BeiR;er_B4#YXaXu)`Gv@$0h9I03hCMai)##6>iS8_#ykiQ?`OIKsW?tez^+-3X$q0HPBQI+ZZ!ObwltHrt|j#`3vL#s"
    b"a)#(Y0c<GD+k}j@Du%_x6sCKJmGdGK5VP2{YC=RPZ1qB{TN-9ba6pfgCK1Ym+T5|%@JTMdCaWJ}C!nzPQWsE_-jvu7xv#>VE+g`2"
    b"QZz6wsVs1*Hl9^YjJVx4){S}_RVLa4G(OS@pccEzc&lgMPQ^OMG6ZUDkUgS?aH@}iwB|Ok)(umb%_^=K7f=!|TFnxlt$X7JpOXTC"
    b"<(RusHzhC}cD6I@PfF~%Kp;@AYt5~#@LYwO>E<CYCeT7qnLr<0Gp>eqeO;i_6j%c%ln#PY@xDTC#t(tm$OSfp4b)W=capD9+o6up"
    b"VeWz%Bn9dY>Nr_&P{2@a4)LBUZuWSq(?m1r<CCu`UV6t%FM>0|NDDD4PVjy<1fup5Di&NOFDB-pkA8A|^h5ag1R-sZMCJXe#o;Ok"
    b"E#CZw)m@c0-;*X*G+@klCku^LMbslo*sb<-OW`03JQJH4zb?xXftHvECPYmgA32tp6m)y<LS0wC*(vxm6rfk2C?K-^1U2h|xUXdY"
    b"*B_sA5{FYJu1IGSzch8(P>4L3x`8qCv)m8lz{a;2)`cbqLaYvMOR1lj9v_WFavS>s@iill+h$@;=r!Ju8-s73NG9`Mz~#0j3MIbX"
    b"4BrMzAm%3cwl!!coA|N^anIfRVck7F-trutPCPC$JjGI-z$vXw^}@i~IdS3(39u=jrvrDvgQwG#0pB8;8+$Ps{lPMf>o?ShqZ6xu"
    b"`BIFpUt?n>k%>bgSji-UKZpv&vO`Q9k8ms&I6nQ=*u=3E;`Pbf(h%em)x>w}ZQ)e$J{Ad%-5+CiUMXMW`H%Asj>l<M*A3LL5fJ~S"
    b"0yD#M4^vN3@feeI_cs1{e$2-4`+4F-PBnhZHz}N=js~aZDMyLsEaB1}juRZ)kwP44<Km;lGJ?V}U4cWA7#xydM0230fccgJnN)&w"
    b">`>8v?{9oOrBD}TJB3phMW>*J2~6GK)GHgiFcvu<xRw+Uh?&AzGI7k|c~W|)JHL3Ge~jyB;FP9hkn1U&lDGh<qzX2OodCw40ifza"
    b"sRN`;0ks*xd`|(cL?Z-Hvps^wKt~TCV5vx9JkU{~o3|wGNPRp-^aQEE_lw9Ig71#R@l6NN*&5EvIHnsIlNiq%I2PHsz_E>E2pTY7"
    b"$MF=#Z>xhil?r%jgHsJ0iw7K^a6Dq5j^od)G52~$Fd*osJJI-@HEgeEj5DsGdA;*^!!_<+_dMQljmQ(|I7{Lh8kIt5wn%)VWjH&h"
    b"tBZ$0Nv>Wt`NQdw@9|G({GNgST14naZ~Lq8Q|!>~=W2RjFCCS>uNzihx<m?8wa!kNURdCpGOXuoM6sOG$gG**OC>{kOURfQq4bW%"
    b"VbncdTB_qNs%=uNB%OP{G?K0fiD?|NcQ_~NC%)Hmg0GZhJjoBvfD9>X)zR0{;G3EutScQILz4=X9+3*tA_ek=M95Dm$(ASI>gWj>"
    b"F)lt?1PrO?5SvJhV@CRW6hIidlO%Uras_kiR4<gqz*})qDJ7A6gb2iN-nr1J2wBIx)ww{QK+@|4RQEs`7ap_!^*a~%F4-hCw|?uL"
    b"3ypCRusI<$3gCifFD}@>`rA7{WLXC)Xz{J}twXMaEZyZCQ34ko)WtY?=YkO~$v0b~Ac5rh_FP3LsxFrazK>R@3vGUY#7y;XE}pNZ"
    b"m1P?&3b?=*0ape|%!GuAm*KmEr35X)gP{M-MP<)2K;TW!sG~t$c=7`@aIvBGCr-DCVi7R|z%MSuO6;j9N~T~jT~O0Wn0ew&FI~pB"
    b"p`rr46B#<B-W2}eB9V2+G4Fb1&~hnOeu1~{67LgVAPZcW5ETIMI~NepMNz(4UL-t8|LLA<<iZN@BAdv2<U)1cxxjqtY(aq9w-%KF"
    b"umCgV7E=`z5V(_%G@qou88qX98IdKSTbiw>MM2wtATu(XqSI<I9TyN4#Fs8aQdAm)4+>B)@8QFg!1L6%&<TEV!i%8X1J=PDUb?6P"
    b"3qh}Cy7=Y-LJ6o}=_?^&Weo9j$cCixQb6@4dh>_S9x;l0z3Q0E9TFr94%g01nL@?30np-u3%z21joapy3i!J0**(TKk!fv8FEY-l"
    b"-}Hjg7bP5`V5*n&O5c7Faus^Iw(bl8XiW*#8=i&^+hb`eK@*S}Uh`W4U<NfbD-_5>76}IASrM=|?b-#t;j0Pp;RhG&9}e8|_$|c+"
    b"bLn|nxwPcy%%$s_YZA!al|{)F7Z_>fP9==w@xpv)nu+qM;Jq9mlpI5%C3H!Xr!K-Loy?5l2l98_h#VOuWO|rQnd&%vi}4Bot51u1"
    b"{K^3S(?W|vP%~y#Fy%rhm{IcJqQDyTsem^$EdD%n;Rr0!-XBq+L8wfWLg5b*<KhcqKtdWnxOnMeB|+VuJQ;g;&pnwjT}TPOTY3Wo"
    b"KDp3qT=3RC`ql-VIWUugOEWHF$G{efjEk27lpjL-sS6h0m@Y8V66`@s@~M-cpb6{37^(5MF1)xEzwi^6BL=u%;)MXD&W$FEE&-lo"
    b"1o_a#w?(m6>|0y%&;<bI6A^WRL@y!XgJ$5M^K^!aS*C!v{wgbIx7U_ekpl5Z;Rtk=y#jn*x{z~$xDQV*B=UG?IO+nzYpnF2feDU*"
    b"AVC2!>dO|yHgsEWy=U^|!elYBsy#{*BJ@g%ThClWkv_U4h|);xgisFD6aEDkRjR{W^)o_4uq~j;QE&~JNC)Ubsewz5#nZc=6k}l0"
    b"(Ha>U)nT7dNZ30>DIVkoAv;LmEWEy>d04OW@(ZM7&W7TfU#N-m^oxf@>BhG+$OT4*+1+PKg=}4~p*7S6k5Pu^)Nn9_pYZ+Pl`gWE"
    b"Uzi@4gPO0w92k^@#4+k(hXPZ5Imfsy77F$^OaVWu&f=kq1Xap2m=yf-p2*-AjtEd9XW|pMZUh3VxG07-T_6`vOT<Dzvxy6JU!uRE"
    b"ski{{Pu~`GsOf?w38+LXdT;|1>LO+ZgD#syzM!9xXLx-nfYwWn1ZyqSvF)FTC=CYU;z&fXUs;$azs^g-4Zh_@IxfMpQkx;A2W(na"
    b"*w5$_4LS)2$9o(PfAlvZho=fWW!_+_6ymspV@Q$-;T%k$_zHWG{rmW+(0e<$4$s1u%>I3RLg>wDS-w4~#1;>9@oD=H(DD;BwhHf{"
    b"{n)KQ)1ROrt`-$Mnf?1GzrocQK~u!!PoQzBm(pz^fcyx?*cWK_gAKAYmJ%IbyiUSzQt_qhP|MWst=S|+pp^Uo4L!>PwDc1+H8)NL"
    b"TK@@Je!@di>o>g~p!*E8=NweIV(D8T*GLUoqgGIaZDk#{2A8E~To-DY$6I4<DuZ;nE7yx@a3*4USx(CnRGehEi%#{$`<B8D6KXGR"
    b"^faG#zK9rPy2?)xzA^JJ#zeR+CzQv!1;)9-q64MNnS0gIsl?!p#~<gDg_>WYSrt(0`>Uo-5>+*H4&aLUEX@}hPNVXo)ydg>IZEf#"
    b"GLJ-ZfceLY6gQ8G8YvF$qO$S`G8It*&(GX?IT%2tF;;_ftht?W0;s%0Vjwk@H1qg|=(+q+Pr~0qKH3`moJ+g981SQwe=+xgzDl0+"
    b"sQ{?i&n?wAS-d`Y6WEeRTyzR&)<IW;Tf7_GfGck~wYJd=DmA%t)nSgVT4}rkDX0NAf?&SbM=1y^(=`gmm2-R(h|^N)8*Rf@a9XGV"
    b"i;=kM=K|=(RN<;X!#~#7ip1RV6DNRl{9NWk9o&S=h;c!KSas8->L($9f5QCfH*$Vi?i4TqCz((AG-~;H={J>Xnuk+2hjc(D(@ra#"
    b"md8k>he*>Chc~49^^vM@;e<+lX8v?fcUPuyD@m5S;5MIzNwiari^@;NKL2Q3l?r7zbB~K%T!C|#*=$xbmswg}cc9;T8x<E%hEWJq"
    b"g$kwsh5@agEL+NPDOQ3B7zt4ajDD}HmHxmbPtjDlM-zGj-ErZ}0AbTfG;?pOX<pY2faV`^CBcj$wfXo)%5jjLbV(n0mF(5|%s2zu"
    b"TQqsjuk=ae@(Kb)4lkpPK$x*>)@jjp>x=ig%BJNJ>S9K(@!o0bl02ABnA+_(zd<vpR&)`y1b($c^hD;5af=7k)?p+fXTXg^>x=g&"
    b"dtIcv<xNOlt~QmKS<Gjk(wT8vwDkmh1gNLhqUGjbxG1E2DY5iN{9Uk%cfoxQC{P+UN&tMShUU$^<m4J`=zTTqY(YO4`{8mUFW`02"
    b"KU*_qf%=FKlW?bO=WXDAXB}|fL>x?YRoQ}$TakBQ<GRo^_qtS-6HWzzT%%on!fDI`^SDdCJw1gSlz3C+20FXL|Ao2rQ8%EM;0z&?"
    b"gIEY**6(5@NABvD2I?MpVP%XnFzRXNzMO%zwGA$sI^U=#^aNoxV;ojOyR%?333&F~Ga|LU8}+7sM<Pgq=hQd#K`C*wCL{sRzr~Np"
    b"O1yrP7X2~ML<uD9iAax&J@AI^3a3G^Z)3k5Y(`V$%E!h2`%=>}aMg7aZg@-pIS3(%+wLQV>1P(uC*%&s$)WexL0RHAsPF6jKV4t<"
    b"n+a*XgR-s*EjTYWq<kKKUJ5Dgw4CynZ<5Fp)ppS;`NdR7%-e&6_k8mMH22Rz`~MWQwfP1;5rrgfL6nB<S~r26!bJ`<=8LYG7dD<y"
    b"@B?MbjJIaskMSm)T3;BY!&dSF4ad0oEMjRe*Z`__{+<ZRe34YA>b_7>9bR6(@FYbw;CvOWtMm1-l|m#rvACzvLmdrxGr{|=1-=K+"
    b"WHm8_({Z#5iMxlqQAKJG5(I=)@DqtGMBGhC<W3t?UvOD6OQigg1t#URc#LakmYDbD!7kd6L$o)O@q~1&-C194s>o>W@%Nh29r)Kk"
    b"hfW)l^YBr21Y4OnL3kswaY8}jQD;~3QFUH>(@nsHMr5lKPK9TT${-v<dIL&TnM|jc4F_#(q33G;(4~BK+r|+KsY<{uR72DWGLB3@"
    b"Z}Zu)zSRocta3TXC!m9EIIZ$iHT7`O#Z$u0iTF!H77x~TT{!r1ia`NfT$frk_GZBet_Q&a3`~73;VpZjaqit4vy|!J0<z_oYV{*?"
    b"UJF5|GE_s!P%$(I1^F81QkYpcOLDlOL**dLATUAHo<jX5IbHCdda3RNI;y=3LBhemO)tAuy=Apt^RvHsoqvp75G*8%BWS3!wuerY"
    b"pO!g<(|W@`pPGp!9qt4dLiTLQI$5+SaK>HGqMl3OItU4ba>j)HS_>7y_%#sF1b?wk=dB;tzjtdkMB_8liJTrIC_SEDT)8fF!07Kw"
    b"HO0yjEy%<eh88#kp9weFKi$>;Na7d=Z+NrT!#L?#g8twZSbUzpub`q`fR9F4)jn`o+6zaeM0UL)K(OQ9mNt?*Yl*)>)z(BG<hGON"
    b"dG4E(KzO0Td-@go4^&|BGG7m5k(%?&Dk0^?J2|PG0>XeO2%e9{ajLuE2qT_Kl`oQFv<<9@b^sHz<Uk48a+Em{+K>4P&L95h(k1<3"
    b"`8>Ef2xO`V4^X8kKaT|&9J`y`bDUqmYNswIC)L84Q<ySg1x}DHsV>F0$D-)lyDTv*$*v!4*rH|SkV>TZ-(Um)(=x%WeV!!M0=3>Y"
    b"6Dq-ZNK7;jAuBAW)q;ux*&>2$GUE99PCjgsye#m*7qL`4g6jQ=k5$uStV9x96H$yjgvtu^SXQJw#&=RVh?MblA?tEpe@+zz@)X*H"
    b"aYYRjoasfC{N>;!e<J1YI$>sUN@A=<He3VDp;*qGm&Mh6^7e?_BG+Kkt8{5Bb~*T!a?)XXtOZOW&Me@t283#M`xfz^ouRBuA%sLD"
    b"Zh8Nanc1Z`jO2PUoeVTq&R4-KfyjQ>mF((P6|CvtR)?%eFa$)?0Yl;OmJHd$bFub-)?hg^p+(5=u_*lPHheW@W&d0qaPwC1kacNd"
    b"F^1Laq7^}u_Y>$8`+iGlLFR@UZ?MB+T89R640?)N0TvJW5+lxTdB@+-dq>lsU^;}FubSpu@MrfPsFan)YW4)dKn6$<EPlpv)P`c<"
    b"*+Q@%7_5Hg5BlNu@-muP^$i@)gw42WFVk4WMkV4#kf)+n%7Hgu7rQ>xh=YvfFa^rY2~S-agab{_;?a%ZB7m;AVMS_C{L~GcUbN#R"
    b"P$EZ{Q^%8w+lo9hubE)y4YkGzIq|b))l|z7zfg-L$gRlB%p~0BMffOFT{YN+nAb#FUqNwY-T>b)s#}~;PpC?UXdxop=LHo(m{~N_"
    b"6D-o8>!@51dS7UrZ&1oWXk8wbs&Ijv2<f)N%1&lRigkMHHn4s(AQ~^ZdBugd0LtfDzKM6(c|%PIt(V^_phDuonA0okq1YI>1au3?"
    b"5=`&_8sK4Lx?k+xLg!-dyg)Ctyr@bM(ucBM0)c^_a0vtXG7HFI8oA;PPS7J--1d?4iqYM{hgO)ohVS==Fh<QMeYWsl8L#=c4?(VM"
    b"HU1k^$J)~4=w2<$KIi(Xa);XE5bynOGkN5%`n@5Mp3$?v^Ud3s`!VK!j9Y(ke#cTU1f6%kdEKDYkunS<7}S;IK^@hZnaH{SFq6kP"
    b"mHiEXR2Ak75D%@%giifjPoiC!M(;v{z;X$v<rTVhR)_0y>9`4{pjK$f;>71&sX7K0Htm3V2T&ASoyE>fg1viytXW-$MH-j`Slbpz"
    b"oBpiNZ%}$*=iN$Sngb<0kG_*&H$L*ME7Ta^qRH8pOH)@MBD9?|<dhV?E93To427DWNJVr?H>a8d6&S*(yJsF(H^DICf^mne4i9cb"
    b"s;p){{cciX<WeoKOI)YWs*)eei$`Fhkp^u6#<VFelaM-^XN(HKN1|yz@f6DLd_nQtg4zyOM@(N1$uyuFU(*>{%#e^ZQ=;fsJO-h4"
    b"hcS=H@pU?(&<98N=!Xf&FjcKheO&sASJkEa5GbqyO*Q{@z82%$?-(b6Y1G^2SR7Cfro7NFP>Si?=u}rB0celD2=@}fJZPmc0dNq2"
    b"sw@c|Boy7a2=FEq<hqUqJ@)nr;$Ed2wgd&$YAq=!m33jYI>Nni?1yzLfqU(M!wk!+UQu`@h4+fq!)3gxEB^_)vaE^};SDtC2h0Lv"
    b"88$XKx0<|2rAu6fy1hL=!s_c*=U$`wl>sa2zCj0SaEAa7LEi<T84q1S{tpHdmovP#aoZCA^=A#uPDQ?II7|;X&i^!Km%irn47463"
    b"Z)2~1zMgO1FRg(t(FIvri<n=qdpK+{p!$t!=AJzMW3e%l7^@>ZKd^(Jx1i{F0@IvKktS8l3eaX;c`$n{2b!)QRc53ZhRdbw?}^`0"
    b"y=p#GJnouZ&y}z9K4;a}xV@}2pz2(E{y=tFu7}>v@0b8anelGq%WUDyb2!EJ<lJ_Hf#K!O*Avw9dYJEzsw9A8EAY$u&CVIekKGEC"
    b"Gm#a~ot)6ZbSJPByv$dOv76;4fY&|V9l2~>lbM9RNuWeS(8HUBd*&F&dY|H*NrYEJv&HRo$oyzBhN&*j%nZCGhv1|v!=DPqgT`h;"
    b"aQ_s1x`zHZPe_j2@$h<49N|_<Jl024^11$ecYb>Pj5u&n3eR0*>|+=BL&q5|q<tnbCC~=I`K0>A>dJCzKXv`5&!2DI{=f41e*_KX"
    b"s;yoXS8M_4vEAq~A^9_!x6Ofbt)P$Fp2@!2`-WS|V&YJ4jmJ^2wz{kY?30)lxC6HT*knj}gQGvVk#Ut4A6NYb9XvqeD;of`n7lw+"
    b"^W|f!6Tu&eA)^}TP6hf2uK;*&+%VALJ7~%I2EBU+ZGVGq9p6C@zDZr|-*>=%gC_dgd4j&ZgQn%+3A!D<gElqp33~NT>f1uiH|WMY"
    b"XeC9^Ouzl3fE%5GjpI!NW1ch6sBWp)Gvg*6(exGWJ!SCF2<-0aeP7~`jQb=`0hI2(K=%xRQQa&Q20H%+{fVG4hKdX{=<Wr2v#PkR"
    b";MLI#%NOX*@g4N_8+3-C4@4q#kDw*}8}x9+r0^uw`X;sh#KnW^aX}eq;TyE@5Xia`h*Tix0iGYDK&3v8n`}O9Fx@7PF~zYY{Lqb}"
    b"3AjBQsR(iE@HM6}jzb))E?i1aI9}pdD`70kINspcK+t0NLN%m~H{FQr(i2V{At;I9_>N->K~+>s8iYgYHW?`p;|v^2IHnGcXE;{V"
    b"CUapJr!cOgF=&&iu|QOP+|J!(RN@mBI3BWbf#U+l7LKLxpPsi76_mr|&2J>U+0RZ%j0z3MBG{259dJx>jCSRaK3?j*=2xI*I94YF"
    b"1&ZS(jy0Sw)_YI(Q(1Tle+}Ld<Am+8hB5BwfoOnZfq`bIYXaP0Qpj-Ug{8|+T@oC-I99~>{k$~BQz4#GZxme&$0?3UiBy}&6;rDr"
    b"QWP+rKjC>3$C8;mU7SoRzi|#^MZ-5Vw)olrtr-0(Z~*EYjaPqeaF!a(xY3nI6Q2nzdHw+Wa9z2iPKG)Lrj7W7S4R^)L6ZzY4|V+k"
    b"nx6BDO3>8=_mc|Wpv4DhusFkqg!~P9z+9Xq{;*yPu&wbg(Dw&u5uaFN0)2v3Z$SmxBu)JUY8GFh8y(?I3JHVvqxTdAd{}U$3J+AG"
    b"gP_^KE;gvE#S_(#fo6jd3E%d@pC6z>z?@sie-c_Hd;J?UX}*;m*6jtlFPm?m`!6X--Th0zjBAn<Kl2R)w9E1->lw<LiqaERGveL^"
    b"qUq){zw{sZB_#F%^VKOSUS`28?nm}yprzXj^zHZ#+SgxPNDqq>i8MjoWiQa<-8-q;MtaXT48-kGCTNA&$E>)0ftK=zKqR7yCWgls"
    b"Xxo029l#74^Kc_Q;R!(M51~m9(3fw}*8XX6I)avD2AXBr;RAG^^eI@JHF<%)Kgtdb$^`8_rggqSJ1;d#s79%HQEjR30>OQD4*_$X"
    b"r+^8E0+w~>39tStrk6l8q#6<+dDPS<dv4_WBYlIu7!_y=Nns1uJ1@{;=K&A?nON^J%}F1{JQ;m1pDs8+S*tbBPpT8?fG!<>gYLhi"
    b"AfpsS@`P7MGip6R`-DT##y9Be!{Wdh`Urae4Z8UNt&kyFoOpPVYKjkdZ&BciphuGz=puRtU3|-0d<kTPfk-mHLEFn`_}n2p>-JYq"
    b"!;~*IQW@3Q`v%?kwm1fwdx0J|ewu~y(xp+wxF7kZvJn62g7o2nkeXQFNK)tNC*7CsJRL}rzCrh1x}&5r3;!=_==~#btchMMm{~ki"
    b"mAzR$>#(o%gl3^U{iItJy2Be0FKU5i;Xeb>=bvlnAsJ#*0T%KCeR;UxfqY`2YfN5L-=0(#q(G_<FDXdo%i<KwPhx$6_$3f?@)F1l"
    b"1v0w5K$qX)lcm1<H)!=6G;`@n!0dOjH^!T8q$FpXBq4u{zp3s$EzS{rq?+jAQy|$(z@q{qvzb2gk$rnv+(v(oY4oN(W!-=DE6qoY"
    b"8-9bnSD>Zl12mT=4*`!SFWp^Hz_R#)S3@(1-a&icpj+>tY4{C#^$uE{yg)Y|ksibG+qPjW;a;E(2AbY8VqtU_^>5JX%Pc6xVrug("
    b"g$HO_kQkqH{M5sr+yLm^Lyanw6&BkOn>^G=HpW}{G#Ti}b0yhZ!frFrc-KQ>kMaEpO~v91^jLh4%mnx8R-pACpjEaRmw`S!K|emH"
    b"^hYg#pzR-^W$^{N#hzRI{siBkop;cG-a=gWo7!&T|8xs6-L0Rb%qR*dlci(?{gyCD3hOfN76VS|N^Dd6gX{msDu>D{oK5fqy+Kq4"
    b"6Cj8E&jkA)oApBn9QScdun8do*4&dH{Y|auSYzdn8+9L*zk-$jc!TDlSLHZbp-AMqu*Q##pnviC|I*UX-)R0u^EaBm(fp0(Z!~|S"
    b"`5VpOX#Pg?H=4iE{Eg;sH2;4?^W4?{FTeeZIT-#C@Pj{Gc|0QFA9Q4k!^y|LKeqb+%9T6^pMQM(63_R`&2oNT{Q=|O7n}VraB$FH"
    b"w^qG&uP3xtLbu=M*UQ0j(P?#rF5j9D`ocmO%m=IfLJ)fKito33-MHNr7M(?}2VgqCJRd9oJlzV<?yy|_ah@;o)gO!e5NA(RJ)z(4"
    b"cIKV_Kxp;my>5$J#(aAo^XpYh5ZcSuV$kmM-LA0Y;`v%=!+&wNx0<*6oql@}FYBoK4^*rD<qu$K{*GzQ#mnAc(ChI6$MMT<ONi&o"
    b"b-O<o261b!SoVRG)?xuzdo5mQ3o+N3x7P6@?zQ{<7S~5izx~U<{L6B+{>TsW<sZ92_Qw@ue4KxsH}m}0uhsEz+MEwxw?DoPhx2d$"
    b"#t8e@fBjeSYXt)Sn13Xf)#?1P{yOYF&gtsof1J~=)#`tIWcx$0|1fm%e=b*Fo9k-%!3aP7<72<NuD(9*tFOcVJkFQD{|kfY!KGiT"
    b"-F&m(?30h(Y6loUHm8r>{40ZNFMB|@L`i=vZXfRE6kqA(^gEKgS~eN3e|!MkJp*=550@lm<ScII)%@#ge*0L=;|yV+fSJ`tIzLq;"
    b"077JRa|bN({5X#{=iBce6OFVwT?TBkKd+K6IQnte=eLjJ*WtQ4eZ+^auhr>z*e_T6c=d5Ud>k%cA6M>oe(({et2jFz;6h;ba7H>9"
    b"r1=H@+MhQu1GZ-LZT6@0JkJ3+-JI8#eF>C(EsHsjxZZs2@Q>f0B4^)B(8u{X%{PmW&F*;kI)98|_yG+4fqzs)S0@(p)2b`5Q`MjB"
    b"B>o9*!)E_U!5__!U#=hzu(i!${|gQuHt`F)7*U_#>i=L+nm}c~+Rt}D?&0g>kAJ+z|M>U=nEUukpZ#AIBoH8o17RJ1UzMBF`Sj~="
    b"49pR)WQeMnoAt+hfBW@u!EZ2FGQoo2UI+i}6?MMm8=#EYh%&$A=U;!(_wiwO%vWHqtMa`1+Rt+&tfr{{6O3<tIWgPYl%S2(Zn0XT"
    b"Z6QBE&hc_S{qh^b@jL~DGa_n~J*j<7K}ta$zdpqvn^cx0S^9%^h2K8@kAHtV`6i?Plp*;E|D6j)&$mT^5YH+4&|!Z-HXihY_iff2"
    b"M*n|Q@<o|%z>>><eEd3JE`ga-U6IR80xtd=!h<NZTYZ7!|CdCg`Tzsd;(svU|Lb+GCZX>OnB#uk-VfjhqaK=TWx>BMAZ)H;h`fI("
    b")Ca16d^~J;_3z%-W%b(|&{Y|)j^~eGgL!^g$zNZGuYY_)-|Xk7c(eJP9sdno2d4j-sQ*GIEY^X*7#08a@ykc!CC}d~7Y3*=psW0}"
    b"`fmsV#D?Ph9rSzt^*8wX;{;&~t*FlrT7RDZ*L40cnTpcg1!DLD-D4h~A<7{@7CTQri2rBWVT56f{)1ih>t9OTo-nEY-w^5#V&@BV"
    b"vx=nC`RiB2`rBU!6eNX?g|z+ll+Opor>`pnehi(zpVB!*_-e}U>8h-Z{8u);`um-}|B|*UWkC2i?dIn={bzD}df)H!<8ifL{`$`y"
    b"?jKCHzg3r3S@z#60>+p8xY-}XvHz=mI>kKSf@JvXV<tNDe*zQqy+BWX((%nDL-G6KkygLy!YgV-{C<p)jsQG=B71)Xvgp}v?eu0h"
    b"PgZ|y_Ui*o``<6<znmaJ#;afc?So0~-EqgdWx-cV82&LPuBVgHFK=NK9ptaf`vpnVWN|pQb<2AL@~ER~`2T=Ru-lx04B%j5`>rVe"
    b"A=;*?d$p-7$M5Hm*#F3(sK{aVFY?TDiRdA*74ScNE0Ep)i@JB)Zsf=k#op^HvZbX?pb7+WBY06kHi`tRFygI2vLp?~l`8=xNT@(0"
    b"lnL<C>hkLIa@LWbY@b=S=gG6?!5+;Q_`Uw5zrdg1eTj&S$czL)Nqsy<w~9b!#E#pJ9eeNCm+oP=bKq)qiHj0*$F20*$KIRvc}FV*"
    b"NE|(hx7sXfC5WZ*koSmyh9IOXV*-A1feJ)84!837MP=vFb-tiwFCp}y2fJYc=h=N=mY`Jyyu=NmO%Asykp-$S&bYiu;5TE>N27v7"
    b"w31_Dn5Uzcs&TCiZZUn<@PGrZ*5Du4J~n)f47vNUv>b-N9ERU8Vdy=UyqH(@sx_|<j8ZU!nupN$Kr8m+0_Z&s+wyKS0m|def(R%?"
    b"jI5PWgr_zN=8I^`8%c2Gz!Zmz>D&uugC9L2H^Hz#1@zq=M&lbexhCEZ<AKMkmayu*fO%eE#vOkIQ|`>d2lyA67RmVpK+62-4eT`p"
    b"8Y8h>OckfF-`f{_dgpOAK?WAih$z^g{tzE4JK!+CG(<iZxZHj)!j`c_=WPE^&M>$i4|ppNNPvi)@f=zMQ2`Hbq=?88;z6=O?Dn_a"
    b"Glyo5P9vwk7>$DH*KovwA7Q4~B+EJH>Q~Nj`&;ku8}H3`7oGEE>=;fgcalbrr(H0No!B1*Fb9({5*%)7>1oLu2s^p@n35ewj?c3A"
    b"xPAg0oM)B-%Z77|2nVZ<!;)A5tTBi=j1U774Zajubb2B%Xeh=gNPlviAnKMGizP;3Pk2yrAXw`vyGgE52*g3sURl=b%PGz`qZtb3"
    b"lRdE}4<Nh+P6Cs_jS!sZu-J9j1GVX96aPsH!)Y0*#7o*Dbwjev-objp)`<bh=h)a3B%1L6VBO$ZKr`k$Laug@gy7IlPA{C%V!{u~"
    b"5~T;T1<c@D0=XCgVSNiLmZQbAKpo_F@!}4I=qK|qrU^pQcXoMn2CM{}MD<$dcwhF<%^aLi7=b6J`;~m5(@B`haYW>gyL9CSkHKI8"
    b"*yN#H5-kRZI<Zk_HqeU05B(i+r%)O8N=zhEmP@_R>ky@khGTj;j77&4A`aq+Up$|@<3f3(*^Ter4)4ZG=zoM$3rp+$>9T#4VG-6j"
    b"34+I2Fqo5&RuC(ArDpfqX|<f{?$!>;m+Cdn9ljCgS!1`^bTeF&Q6oK740w5+^vqL>ms4GjqAfL%a>t)LtNJ7t7K!je^u#5p5+=`D"
    b"1GllPWnIAQ)zvcO#@I7gZo=Pt#MNWJaH~!Va)AsIBI>>P+}YUJ0AYEE8lhTUaPP1&=i|Eo-w8T%=YI%1dg+Dn&>O;8Ul0W4f!QkJ"
    b";U5<>Qn`Rw`_spgl-dzM0NcE9uZi6cQm(jn{z#kJJ8qwUT~rk&em|HL=<G`>;W>gT9N^oi%{@V069Kv49xU+SN0lEBh5)&VTtgMF"
    b"@L!xFl)fIcRu|(!G$f%Mgz-J@c7c9DH!F`L{2(!P{^CHv*RQwnTjjC7oxlKAlYvBWwFKw<oi+eJjsu{78?{Pf$9dhtx6W$^e<d<D"
    b"HCeznqQ&Ct*EP{%Tz&nzx|MFdT2ES!CllGaXk0*q?;0Eh1_9QV0*syqaBCI7N#A=2qandWWd<;XqY*H8t%^2LVix#Kb|SEzYO!W("
    b"v7!&5pJ_}-s=K?E*^Xr`zWQnlTTiCm))BF2^=eUdqo#M`;lE8clKEKCp?>gVfsizcYb6I{kQ<{%yq}f)&s(MBLM^w1)v%VRRQ!@V"
    b"SxJEZ06f6DAb-GvyaNBr2S+@{AVi(vbgu7F1^aX79NrE6Xz291=ldJ)oukX{tM<V`7np@HNPi$L0|f<MJs#goH~irbix}u)Spir;"
    b"uc8+3_E(k19oXhyeO0Zg_Y-6zTl9LPK!s_dllM$KEN>)9fd3PaBFiYBJCAke^!xys*T@0!yW~7JoU`t!2W#?JtvK-jWcv`s8(`F4"
    b"$TsRFSjGlYA%0}cOaot5D?{tcEqGZEYQrM7eL1s~Xi|v*mpA}%$5N(Rr$Rmy`rJ7RMsr)429;@2ncn#3cCNZ#tzZ{xs{b@O+qnGH"
    b"=qv)!D_q1RPy!W44Qf(uN0p0%2{Rse<HTBFF{u}~ATOfYZ9Kh+9lW7HWWu5#Xc7PD5LUc$&fn-PK#W%?AuP!GKCTKQMif58twiQ`"
    b"`SqqmF-PZ@B=Gm`BM>&scV9X0y9b?9=d5?S-#I@w>pAD&oj{vs7v0m7^At=6&qZi(zjxuJU^<s)@Z#X~n-k}_b8>0EJL()>P(R<k"
    b"yKv5r%znOobMBl#Z{EUxDVXifx${44?UtJr=iNV=?+!Z0r_LUT0?y$#Z%$7y#5+Fa#nFaW9k{LIVyjhclI{iPmFBSsEI}bI@#~`b"
    b"E>ZBquhKktoSSNVs;?0eC^!fwrNOOP3@a8*g(xr$Pzt0=*8v6=@B=wKN3elF4f+#*@WHv6Jk4$$-~;=3*7t9+EE%F-70?gQuEA|F"
    b"t6_#?rdq0(pr<eEwO7!)qCiO8;vijtm=#1Z()LQZ4FA>%HwkkC!Ftvj^+Cl6=7aJJqfH>}4#Ntjc)9qBu33FR+k4&|aJFFEu;&K)"
    b"w!*r2#N(9H3>G)4MFj<~d`9z)I1n5#6mXzxyJ?7x6vS##bmkU_KtL<zJOvXVZRwf=IR$5yUG2;xA31cql=SbzG4a-@YXRQZzsI$>"
    b"4JJe9L-542!7QOW3n!AFldMFwS`vLE_6L6A|C{1blzD^)AN<@d>A(aXg69>Z)K<w|%v|G9v*ZqeHkuECEV}W;gEKt!yur_9aXc7}"
    b"LGZ9t8ycNU$`2#|!DEs)R**zZtt+Z-b=|tQci3?R;_?d*gqC>jrjVdsgHu|dJl+u^Rz-N#3fNHN>+r~|(bQ_}HmL?Sj}_{Ag`5dm"
    b")|sZ+nf#vaHkU4fzD}tFtwe(14t|OWn$uxcuM`=}&yT$Q)04yQ+Y*YC6F9#Sz-W9UFFIDWt#C(mzG7)C14Yr!Ss0f-07WT9z@AC&"
    b"3@IctUWOzkUh-9JzC3lwI&fW@+H>4jf>Tofq3f*z%U1mAdILIBeA&>O#IChk#6g-gTFOO@%5D?oB7g>R5&aUPFp2`e%2rLX`)~z~"
    b"pd81t0<vqxKO(nVuM+=D&$fzxglQw`VaxeThHUdEsv$ECl_C<clG;_Qjg@zD>&lW<ZhM;;?PfjcYWCh#4j73u^6+ZR^1<_l4K*^u"
    b"uJW*H+|_maPE(-GB?=-%WM+9xBSVYOcir+2;TTSHVxh`2Am;`5b=NH+RptX8zaf4-p!Lp+7jPJ&w%m7K5}y}5yhH;N<Z~zEX|Mr+"
    b"g6Ylt7P!0loY*&1iq3<nb3gW>R<F}O5}0^=+&u+waE44{pQu;aISZnV+4wP-IEQC%+jwuVn9P|4MEzxOx0ulJ0{!Zb=Noj1TqXqv"
    b">o)Gk@xq^Yvhl)g2oHG&gWR@|49H+~(;AKkbN#)c=pM&p+%O#k1*la@?mmmyG?qXuACB51rLVRz#neI*C04eHW38oX04EV&Rcp*J"
    b"L6669lDE*fqfm$^Uwu_*yc`!{F}HaB$HZWvZoJSGJPW|SLTZD$RnimHu-^g_;i^+H3c{*TxjX+c)ka<u`Y6z@fmXg{{WvE<NIdmo"
    b"%6B;T<7mD>&2umXzU}R0*IE(aox>VUf(^RL0Eu!U^!;V$bcTNc1fGm+dgY+Ogt#(7bU>9p8$BT>QU+)zp|nULD5b;#=j>^I8={@h"
    b";Ddj|S5ArT6DsDQALSR~LI-Hy%#UE%#BXswB7go6hg13e$3?JE<s$WsH<SE@R%-qbT96MG(FE^Xj7G$>DEN^s<iyiIW4m<eg!Uz*"
    b"(GzdvZ+?3_znd_;NEUc^aeQ<}PhRBRTB#0xpxaTDt>z!Nw0tB=;H(dU*A4+0;CzT-68qs}$(cj>7wxk%?|r9t4w4UGm@ARtZ-4zK"
    b"rw<#**+08vk!v4jIvx+4YPnY1@E1e(1qd)8zjz?9pziRZ)AK-J0c>t~)#kRhQ`^-`oOQqL9B~0_y-lZ~itk@^-*>!kx(65Upm@Dj"
    b"Nxga3A)yMIs;NpBrx)!b@8I+T4L$2Sspm)ClMcS9H5+=T-l5!=>6Gf~rjr4#*M4uUtzf2VQx|a8&}9g1Tom;H4FI|J014*6A8c+u"
    b"j6aOa(;&PFU|-yq!{}y{B$V>(cD8vij_JOMD*><rygHiREXMIIK`Yc6Wte=Jd*}GwpNr0Y>>R)6#})eU<1ikKai4`z`2{X6nH_kS"
    b"y(2^c)su&ZGTz?|fQFX`;oaulW(b6IbM&xzUj?Bh8VB*F`{M8$Ag!J-YJuv5Mss&qA8l24``gVR@N0wSz~9|%RCcy^cB_6R*y@i)"
    b"wOX*d+Yh!z)u2{sHfp1to&IpNGivNq-52_8DnQ(EUOLrEts(x<>+Z=x=UY{xT9aj79Cmxh-?V!juh)SWQGgwv0sa>v7d!7&zb_ZQ"
    b"AO2MPSVSED9;wpz|L7vSSnd{I9JG61;}|}#^sBX6#eH$sKIzb;d|utI)$7~hiT8$|jq23~JiEYC5g#;a!`%T?d(#sL>V6*hqxz^1"
    b"gSx!v9MF^9LBBd^xGzq7?UT11dNdmKN6lULMNbqN^_z|D9hay!AQ3ImaqoSnUi049n%?<EyLYkYgp$m{NXB@q@;%!Iap<&h(Udiq"
    b"4)L1d<pxq(Lbb(ww6TLvUVQf1XL7?!YP&JOd-&lPug~#r9>4>!odVe?zj)CL7BLXuyXZcs*PKEdNb+s4Q7cz8YW;8<1QR~{P#x1f"
    b"ZX<BK+rzWr#f5GIa9=G0XCtl@H_6O48pnetzLyntzA@RuLY=vf;x-?7^Y}&gyzP*906g<_j>>UhHQM(;=cahP69+c~hJ@?^grRU^"
    b"umhvHK$}N4L%_ROps%FEVD<<gY+?)k(4WD`UY3LnXE?tF%8HZA+zf7^^8jWn9K@T#P6&|j`~p|1d^ePq4TIY-B(qU8aiBSd^U!B8"
    b"1<u$quEh&U)A^5neE0(-zi0)aP7r=1DE`w7VT+gT=@YD#uqFb85(e+|=)C)n{HWc4C&<JlrD{})o~dG7^V{xOQf#N9o~dFreuidN"
    b"Y^Zd$FRSlV0FSA!&OU5LSj7H#GM+!NeADB*F1DgnSLB^XSUGq+1^&RF62peG2DKx!Jn_f#TfAd^avsKLzu{Dy8&bhTlS>!mveol>"
    b"ID12@AY`eWM!VW=<N)v_f`hW;^iGd8v?11Y5eo#30rCuWM}!d2`b;$Z->da0!20|-m<sDs?$Cj@yL!YUb02vB?jZ+4zkwA8rabx0"
    b"SDwjlam~AjdQ*BZ8|a0pZ=OG=XCObEgwsIO!yDPmW4`3Y``rX$6i`nGfu}cS0+S^~>-x(W1X3@#8{MNTQN4ieK30@!Y5cdkOZSxJ"
    b"l&w_imNr#{uTrTuUUXlt1-hw00R<%*T**PJ9{O5zHol_1CWr|KA|Bs5!V&%a$Aoyri$2~Wz2u$$G9itKB++6TD^~`fJBbOsG+^<k"
    b"#=SV(Fh_`ZgQo%T+x}p%KsqG|5K&bGC#W(|!C*2H)tCwj(~4L*5(wC3=bM0?6{6sWV30T<i~>NkC?MsqBI4Aydw)D3?}~6r&}i(^"
    b"CWLmLoGJQC(&ryr^5#}vs)4vemQx^oXy(XhcEuG$dG!VseFy>$TCy#s1GHbc#cQ>aQ@C}$`pT)+i|}(>*L27l*hJlCplcyTE<Qso"
    b"5$x!j1>R#t!5|=)lzMFg1Xg|Sv>WYIa}}C%?x;}i6ySiYm7HdA-JV=d$LNQE1Q1%6&^IcCOVfC1`_+v4o%@pXqn_#q^@S`*Xgarx"
    b"bZ40<0+65-O!w9@6LQ;d_+AEfLw`JkQ^2(Q7`7h27^2N-G&Hp=pF5{?*s6`DNDa%7e3C+IFu2E^a`_SDVUSrqpp_#Yg=Bx|JXSUz"
    b"t7ZF?z-%>WwF&}}YDH4^7|$v+9YqT!t&L5+_ss^IDYlO;t!oI}hq;QioK-Y2s*y#iUxipTYo{15=z2Ph9CGW`EVyF9xCT#YF8ci5"
    b"sAF`2CW+gJf&8u=h-<0`v3B3g>X#P=t@{Jw8X#stkhnT|5NH^c--Rx_hsZlmy$28D;rw=ULP|Taa^Z|FcQjhM&6Je4I6Y16@+hwA"
    b"uTXcTy{qZ(Y8CC>sBToNC1e;zE&4%7@L1n2AvZ|>Hb=V8QgDMNOL#jkyrw4Ux=pH8sh8N0#ab7KkXOG(HJjF&!uldx6$$xcy`J0H"
    b"vTECP-6~@Lyl38WqnZd<DVlX63Uuo#i5&d6i=6`QbEx^)EtYe~OK4uFQC0<EXZ4|dHmPrwQFchOXx45vcS9VbzA#?QP~Jd=F1LXG"
    b"12ys=;0KALNklqIXwSF;i7dNu-JPf=3^t%sFgj2q4~D2Ddm$ZHN5On>t8C-@$V!8#R3f%na(nXykjE=x1L2=*#rU0&Gb%xFgj)hy"
    b"jF3DKJcU49V1Wbj=>q<5LwPJHQ(ZJ3AK>Ydp5v@|;vSD<*zh;gl!+wBREdYiY*5tTzIK$nhu2U8=aqw`PCb0(Na1gd<}as;%Qo8Q"
    b"(T9t9JRTwkxG}gL&k*pQrC)|;+9Z5Hd&osh#_WaJfY6oTrTp&DBMS-xiAj-1Mp#m7LjkCt@Qve}TN65tKDPw{q=3!*g)6^)4GeuT"
    b"u`q-WoLRgp*dwh&e{d4gK50v4QMpC%#F2#oPSc+AMNBA)^8mnf&on8tvLfRcEwzRR<P4z+$E@{Z<{PEa;BgirpE19U$f21<0XIgi"
    b"#6q0)Qi~pi^KcMOgbc!<om)5^Q8oV(<<^%Dh!_EB8<0Geoo)sPG=X>=3t5!}qanIooBOONRUo*7o=j<oL}o)`z<ug@XdU8t1(amy"
    b";zw*$G_y;~XeGAW_a@;@3q>_{@1CpQ8r4T|Xy08D-^dV<zOppp&^z%Mo|qLq)efGm@_VX`Y8%R^?=O;(iF;@<GPXCA!@#3FAw(!H"
    b">$`$pEB3D{*(!0LRS`FsD0srRWKbIdu7$>0aQ1XD-v~z={ctfI#=;555!V`SW(%oVg#E^CCnKeu_{>p?$#F#g)nqXMQ8(#D#`l%&"
    b"gj;HznH(tp#8h=LujzFYQaGXx+q0`d;=C(`S;>()F$@2lf~o8+-JV-=%>D>FN}xT3LKO*7ffxFvvjb#d1B8*3rIVO@s+EWjtEkip"
    b"N=51{*u3O+lvv^$#7gx$O|j&X)1Fwq=3=xq<;w4Y0BYg6E7qCLL4ag)YY33HvZ`>_IrrBs>T*1M27-O_+Ysz`#Uu8odIlm9lQs<="
    b"Jb6ZVcRsKf(?H|Z@MsfXU#=wmh+$Avot&4@@5Ky_9Q-?>UH#IT^0h)H$Om$F6j+2*ydyty{0IL@@pD`qZ{?v!<&L-vNV3UB{vE{%"
    b"Xra9!e@gTa$#M%#YZA-O!2}&gs5FmbpmYbsyl}~cn@)}>B1#HQLAekscCT16h?Y|B<8w*Dn3nNVZb@?lpkbC_7Cb%<3fy>>KPjY6"
    b"PknXNH+_lJw<1?);Xg%fa@m7izf;hS8@P;g#9K@~{nCo(gk48Hr8i>4p;s?ULQ5XZSltaRp-p#5=~AgM-tFRwFgU(|(BTOMbFxU%"
    b"-N!@yy95k!D>^ilUJyp+ssGUfcfo4aK(ctSjGMS-;-bU!epRSU*HJuWFRTMcMD_uP2j~wdCQx2Rp^p==im8AB1f~#_Z_3WZzv~bE"
    b"y?i%Ab}%e{>5S(bAcC8RogKvNR7>VPo5-q4!yKS1u($F0J3vWmFj?T`Bw;s&<5`R+bJ&hz&iS5AOp+9PkUUn2+rdS|FI9}=g#V@4"
    b"bKRg$=VtqhA==<o%jK%L9~Z*8@=+ZTE|3SNL5VYG4;5=AS9fLphE_g{Nl<VFPoAN*T`HCz?;>9w?nq9W?~Mf4-)dFL)pFGg@#3ap"
    b"U#J_{Rt8msHUQTuaR|mkl^$E}qqn^`m*-yl@}PUMC$|X5z$8M9788QRR#tc&tFio_JJPmM+|H8ToLq7F<`*yeCL4nZ$u{Gu=|3)o"
    b"pR(9?;=~XwsgO0v^;G(eszP+gS|#&lF`dE?TDgZ5pHDjFOLfeke`W`YX5-eSA!GV96=I!_x>6HzS2Es;@mP(iA`#r65?P)@Ifd(Y"
    b"f&P%pE5rlEY^zEv0t~`vn5vfHlwL|Hoi6E$c8)%$4;f$#iT=$nSme#kf;egSle=%A9Fp^V?Ie$1X{ROhz<TGAeAH=bf>TdlC5Nm{"
    b"W1qsgzrV<kT|8P*%aSd_1m^M5s6bDb<H9ly-JG7!ogP(o+J_gN9vovDZ6PRoL?<wy5+0QPd>-7*gw-jmc?#BG;=_?cu1G?>C1q9s"
    b"NAh4EoA*R{<6TFvNYkC)OH#;3l;6nuTUOA95XsUCgMgB>G$;xCgp#l?KoV18?#XfATpqmbT)3r#Og-G9<&6LW8-+PB)g5B}nBD>#"
    b"n1Afz<%3{_TUiBfNvR{{XW8{X!!gTS18mJBf0lF)dv1?oRmccQCCf>kcY$YvxLh*B&*x5Ch%}pLPp5TJ5o-`@Hj98C8K7zdSyjFw"
    b"6`uMQP)3A8(tro?z@JeZLp+VqI@m`e0}8w-E&~P;9N}gAm@HzWm98et4f7d<9!@}9QsIlZD1=FC-NO8778FppEPEchM0j3C*3`?R"
    b"F9t5?Qi&U<l}b^37~L*Hnr+1K;*OoE0#u(nGGYc9x#dmAQoat^dTeus)-EhO1GfqUE-K(-*j7VWj%ZBF3wsM6rpN`_`%6!JU6tR0"
    b"GZkJWmhr-(X+9o&U{g0`Vog>jDawc>Vt`n~K?w@g3|qS<>RZt`pP-<^Tm^e5QD`?@ShH_X`h%{jBm(nFk5>UJE+>-rFhHf*3Fc%A"
    b"N>%87R$4tR>z_`j0MJ4AeW&*}9gIQ^Az5CbL6AKh8|G&VkndQajol@~Tg|@V$4bN!f}c;oR+F1wGZ*H3ypf_FUkI>8UEoKPF<P}#"
    b"7^*LZQcxEvBz5*=RzEvM`1#y9+uu|-hVj&&#kV2y2oqBCk~L<$7>$4&Qrti`=z~?53}GYO2Pt46$KW+BvJu1KSXkjIQ9Ylb0FK{-"
    b"T}GjuQi8#i$+quZr?6+FDyBJ$<ux%no@$j4T0r_cEM>txB-3MIgv&gHjB}VQrG6Q{=Vaj}A6HIN>x(!UcPpRt^Cv+MIFpb<i1A<T"
    b")vt@<p_&JJXz?b_B2h-LLa*M`GNyOYJdw9j;@*`hkXaU7)lBnz%d3hN7q!Kbi;{o8H3#-7Kq@BIUULik4}t+=>QX46J$)7qsI@V0"
    b"Ko{h-<xo>9Rzr~8*{>(3&gum@+lTW5IJO%)8vHqPP+tr+Q+?FRql<`Awuw9Z^(Hpymp-JmW|3k<IP9nJ5QWp5#F~S`5Cc7C+#yrb"
    b"`K^zp^5{B<qmt-kl2&0uleof>w|RDg{gTs9W|czgK{XiGO;I1n;}tx~#)ZNF)3}Izy9MO0-A&d7WOElaF{^eFn!zmFN%(P%r7vX`"
    b"K3QI9w&a)kmes^hc17_5ON_atjWjz=N!5&Lxk2ej{zLO|p@CmhS+x`>F*>oOEH$P@Kh+Uh6&IZ;h;jZwAE$^+CR%J+x&Z|;b5YQn"
    b"l!#I^>+ABXP-0O>=xW;1lQgF)@NgAZS`go07rAcHc?ErQ{*vH_^h5w0TSa=!5oRW$WR6W-_bAT;j0Y(=bNQFVc#1$L)CWb(+#rMV"
    b"!Ly3t^P0U~NhC~Gl(#4%Gl$@>HNGCdaa10NFUe0?>6leCcye;nLb33Cw1iSWkp*9gT|0w8PB7{YJRwDO;+LdB;nis+QVz{fOU=}5"
    b"(6V8O4nX>Nv~*mOOf+pu@l~^GQ0ihWurDuvi~p3g1!*N;OZmI3m0f4+Hf!lWN@@3y7XFrZop#r^&dGte@$;rZNG^T62A)uhCl^vB"
    b"dHrE%mOuOKvr}|*2lhWX2z#g*5#pGB9`a(6WQ@=#{46^J>t=nT89kI3I}$JYvnWJWB}JH>#^P6|+><Qul)M|<4O>_AsLbvgcodf0"
    b"jXSsG&c-wNS2U~P6Mfu`jo~=P(i>2212_P*>gEW%P|LU^(jp&X-&#o@DL5$fp)~Mk=nCS6i}`FZ=i6uu@*}>D?*e$!s_s+_GKEme"
    b"ydlv7bKM&)q3aPN6KY+Ic0ussIk1?~)dt3R-n%ZQrjf4PrZSqpH$c}!88DXv5wtRw#NuXi#l>ccjtvpTRVOtJw(NNrjKK5CgK+j#"
    b"C@K@aL*d)RgG;U;1t!kWdyjD$28_4H9^rF;JS|Wtb%n6+#h^&#wwU49NXGslFGv3ghoIjLPbhH+-3uqamjv&PkGE;aqKDxm-V}FC"
    b"qX%z%cT<KvN#u$hGv)nq8RI&$RtsY_3yVK9-^rI|){-d&Hujy_c#2l6qyXBu3B#d?HoS>3;K<3ydabJmaDb^OIR%P;TuRck6qV`Q"
    b"7WDKrGvYLD_+wc>W^-BG3qUe-0mXQ=G7&@I>=D>-Fb{ys|MV};j&nQ?lRIH-=xVQVO}wCsQ|7K{rZe4`fBN^i@R;KK1Wo}R!N-GJ"
    b")O1Y$_Sb(#EghhRvzV%7#^OcM@SXnyrl7bRPeZ(fq)s%hIq?3~7Vl-!VmxxVXe>ivqp3i1uiCgSmg5;LVxjMTk0H*h#jDD-KJgen"
    b"tWNU@oaSq%THEGOU!?NXVQ12gq{e$rWs~GI0DbDT&-c4sx2Sa#nLG_@S!C>RDYu3w$(Zi3lS4^jyZWsxE-35KAR@+*1EMUZ7&O8|"
    b"t#85ostaxNWWm5ikRnxCGy>I2x%E};t;&u<1*3O}54B9p?9|j8fxxo}77?5{0w<6tefkBd5_}H;LV{_ChObg%mib^bDzUn;;X<Pm"
    b"l$8j^ZO$;y9fqwa!`FI^@n)~qyf$s4Q$xpUe`wjJaz)>OssOI3S&*Ag3xS@~C76`GoIa^qdXMD8wfd9HlGz;@bUhVuofaVzaa|m{"
    b"$a#M;EPqj{k&{qC-@#&uV~=ShFqp`P>m^EJZ;(iUCco7hu)Y|3gWZ{Ams*Y<gh4-{C`t~hDuF|EIm!#ul@dqjVXC*uVg*I-B!#GO"
    b"H0m53rn!q`Xf5$qcCy8PgejLo&uo2(%TzACnPHIx{<K`l&T3mT0}RUx7)b@W+|U<Vqn5}xk=3@)YmbvmzznwZ)hHz=T+2OcpPyUi"
    b"Lfj)#taD(BA|KI>`OQ+|+stmwtyB<j`JrIp^0r0#H*+W*1u5m&EI3-=9$?{XH8Vd6;#{y(sf;SSTf-n|?rt^w`p&4iRqI#!!^#dk"
    b"scr>+ANU#H6#x#qN1c=QF-4=`I2j_!3+0a!g?gQ%jwMdW&3Jyh=yQY+Kl(A=+2S}MQ7{2%B8WF-6rjy}gu038Zp>B%{5RbbEsjWY"
    b"w?C@X2RqHazq4H*>{k4(pg$P)gHg58=nuEIE8DfLdVQ-3rG|~#Xf)i#6n*tke|NYw+-}NV|3i0Qk51xmRVqPa6jVpMFfsMvFz9a$"
    b"`n$E=(XhX>UEOLlcDMS2T63$u)vOG5`hE>MQEBW}M}QMSMMA}}ISJHCb5IMms+eGJv{QvTyOsWSrCF^vcls5Kf8y7+cZ1>XXm@+J"
    b"={H8ThCiqd`;8_5-D(W_Y8l#?-Q_#)@Th(MPJ>_FsSWDTuj)>-QW*?uRp@E0+Ncf&!Kl_BY;Elhn|&B~Eof|Q`Hh{e?Ro>MZU?n~"
    b"ZF^@&&4qxQ3fhp2==AXLymLYCwo<QPrQT9Fp6y1xSux<Lzz`J%SW)<rWUO&oPNs@P1Fhv(6kbBs*TYpb61Z<KyWU0jxYP5__uEJK"
    b"x?X$n_Of$+;i>R1Uw2OqDCMIYOh%Z?WiVR+jdtnI^e)7|$ndKy2967o^56r22XYTR$B;-J;vWGmDW(u}Qa}<4Bljo#u~*sYe{`?*"
    b"_BN`(gVi|X2?ZNbI!Mf}Qnc{+I11<x6OI(KkH#)|(T=>n;GU^##LP3jRyh>U4-}sWZL91ex^RlX%aq?HMiWwC{Gb@{er8nnRc9KW"
    b"rs?fu6Y5e2D)uPhZIHE@fJm_D%TQtHCV*FN$bhT3Qi)(kgDJ^8A%>8IX+e^FQ#1-FRp!|!$Ro-{psqTh=;$mNf{IEsqB)6~j*zz2"
    b"m58R#p~!W?nUJoN8B5688Z!okf6I)C<S2CDQ^+_z^s%IdEMM~BKbtIK!Ya18B-~2WgRG+`m9xl(2{=fZUc%{|!t%%*aFjbx9Kvu`"
    b"g&2rdvnKf*UBW0dskH9&2T_Phk%<iPLk$FIoE&Smz##Nfz__xB5T;batYCS9!Ndz`DhK?!`~9N|>M63l5flxjHL6IV<&3Ssh3$L6"
    b"My^+|m|fbyLlL;n!Az38kXfeub0;O6!(<_1i#Q&A%7-*!Gio9`B2%cM6FhHn&X_XLy&T@86tYB4L_VF(Wa+CkecrPW?DP?Fy_8!9"
    b"=+^W^Ne-g)`MOH3Mn{P;2~G>dn48GIyW>f)PpeKR?Ccw9wj4#DGjB|;u~ySuH1rP))ie1|dPKNO{4vf2h_9I9t(847E!?V}n672v"
    b"{3N5u`fFhL4-dQhn1Qb9Y1j&T*uu$LnN>sErBP$0;yUHS46_PqK{k_!O8wvwHnzZ6CLtI&4%2@LJ8zl43+0(=(?M-K;IZagtPZn("
    b"xM;uiF5A5eBVbj7&6s<g%k$0wOyJutMiiu@zaTiA5|^y)pwEk_B%U>PECP!B6eyB^jmuUm^@gZlmG!HYt;WjwLs@p1)DPsdU{(E^"
    b">_4)hqJBd@1NOC2ENb4Rrr)esFx1gTUOez8hA->_#EAl0$cZ}1Awte&2H7xQ5kPn)R{R2glKo`dY7{L+xoxPR{W6PjP;w7-mq_?2"
    b"vDpy4PC*=ggssx5*NWB}H)MyIM1WH75sRUvC<vw=AmG$qinj}HC`3Q)qA^wCAzBVWU9;r@-~v)oT~ZJ?1V-&k7lG5b>zp5T&TEzC"
    b"zH>qM;??RNr&imb^hx5L7!bjysJobH4Ub;jdYoe|IY*N`zHA|kUStIfuuYLRYK&-=Mv2&Q{#B)STf-#?E3vlfW6^;CQ>zisowV6I"
    b"jT(1(eC1xeKih^K>Ry*soc=2e9YdWgA|qoOuYd0Bw=bF?U^!=k<Rjj^U5tkTS}!7xGUe<PaKL`RV?Cw|6zAQ+ao4$rV&NLI5m3j)"
    b"w%gjJUt%`4E5@&y{%cUBU)5y;?o#j99xqj$O(vcQ*>P35c3wKo?EAqYia1wxCHu0!h@U(ReK(=^3Ef~*&dFft#j~-X9@GKyM8wTu"
    b"qa0?fRQb%MwRKl22Wx=BHs>CjK7Iv4UBxnemVK@2V+3o=435e&ktbyIP-Zs3K@qQ3sWvuhm0A;3>Cum|tI<x~nw2L&Gq2!IwW{e@"
    b"0z}Z*d@@rS)+bE@wdTmX(_<<o+WQbZY4Al19~=d$_Imqp#vgRf%QwNifF<?$<ybfDp@z6l2|luPm1f5Byv#(_8fwEr@=}$B|3MP&"
    b"MXSxBr{$Q@wwU^*ry=uWkw(K2`O@?@OrR3+2#zrU8WfqiEe*zkOU4;OU6rpXYEG)mDgfq8=~%Dz!rDEouQq}?yZMa@{IIRaESzCp"
    b"k(5QRUJ_>z$w)O@f^FCeE|+vA?@}pcTGz1|DNh^;L{?5Hv=6dQJt9m+;w80#jbKz!O^zjUOkxeD*}lIEhbjty#$+Hxle55^k%#u$"
    b"M)dT>vC%}iHu%Ug@g{jK7$h0#v5baR-LltBQD3by;?zmIm{M)YS!COz+m9jT8O!wV^=qd_3CBobg)JBHSv{4<K!(DRHch0(fSKno"
    b"h8&5$hyyENfMr~bVo~!Z!iTiR!kfs{hA22Vue_4*D`#TmpjyghskUX#qnf8brXw7#Gt2m)U9G?`S?+v*8AN;KR2xl`Zt%$0KqeY9"
    b"mA+OHFL0i`JG9y?*vjQ?E|WsbJq(pql+q2(<f;Kk)fBiuT&LRDf<ex1?QHTl$}7QQo*&H@Gl9BEm{dC6H!=Q@$afSYhmV$gsL#|O"
    b"v8H0crl1s0qU>}ciYp)le45?CB=94lCz2r11E#E_p^7NN;$pSV=xFS?g!ra-@LYciJ^qbZXIb0Tf!;QSrmHkd93+`o#_CRGi&)2o"
    b"jdM&3E2#)D6HAM=9j!%rxHU+RRsj^@nya}@XM~t_dQdTYkPS|n*Of{$XHyy?nQ?5ZUMw44di(?^^(;M7p1Gy{QG_}d%o?LHd5G1+"
    b"0erD{eU0cb8F@1cL>wQfe$q*jI!Kmwv(i{+C2eC*XYIj{HKDf(M3|_%S%D!tqO72dn5${{&x4JD9aVH2ymuDJpF@pr;?Z~`p;a3|"
    b"RhN)sstRIl=%Mm4kZd+x=(FQ;iy$T-bX!pcm4nT!5ZT2CvvcybvrDwv6`g7c(QY)xAo+9~-aEbM>|?e>@2GvT|IRx-Ir`2mt~g9M"
    b"s$33}D1-Tk066xL03_?6Y-J0BCP~j1TxQkE%Al%Hb1{|C7Lz5W3<A_)GtzSA7Sr(d&%NVJ?ikE|S$N?zj5NVyx2mNZJUiNCVBdDn"
    b"<b_Y1=wDM&e=%q%_w1FJ@vjo8lCMP8+nFMIQhMu{A;zqGM|2~J*nq>$+&>sm@7B1Ta5ik%k%u9PL#7ORsolz&Q>t!V((#jdCjcES"
    b"Bb&qOe{CMGM5Huxx`EMiVXMt2fr)*+_nr#rX&|2d;+6cBMK|q)P8QazYu>&8%2meLS*w><%niYMvxv(}2?SFI`Zp)eM<&Jx4^Rd9"
    b"CWfR^F(;0>!ktz89kRela0Tqdl6HkOt2cy?(=-3N#U-mtT9=ZwbvBlC0rQbf!ZmtuJ0|_-BrM_Av1m4Zoste*PlnHAyU8jUv2sh+"
    b"EVHo{8B;8{&@^P$2d_>t3X-f&N9)*M&|Hp$;6@_877TR*rD)E2HwgfLlmOB)u5F>X&RQq;%A=Ym?zzV`l2bQ3sU*P5vwSU>eBR4V"
    b"rq27zlkV}^QRldGasgODJ{e>wqaFA*svv>^CS>7@*q{peT`IVQ%5HK3@L0&ddg*96Sejs8B-PPWRq+BC!sscjhs<EKELThwxpIjh"
    b"ka5LNF4{sw;bam-?jD8^m<JQ@CYT1%c;N9xr^obz;z5r99lUusTfP|X<9J4~01;$jR3(g<JU%G+-IjboevEXE?~zFKQ8mDMl(^^Q"
    b"Lv^hUNJrn)l`foTg;Yp5F<tpLjd#J^=fr+5jcZ3kagNb8Fg}N_7nj@&M#~dc{S??uzdnSY&BnS+U4n8ln;~CX5-2yTQdZ;9F0?Jz"
    b"rz!TF+y=8Z_huosArMwXa)wex$XUgcNugD~8adnJ*dw<|a*|4g5SA#e1yM!21JuE+XLFZE2U;8n6&D5<Me<*gg#OWCIob@~vL<(u"
    b"vhGVo)=Ii>fJh!^nL1TpzY7;hZ^Sflc%Rw8P+6UmLBb%KSNLA3Q$ClG>HyvMFM3Dk7w6{cpyLc$H5f`JN`SzT{|6N~SGMbv=N!)M"
    b"hcQ1a*;MVBWzQ%x#F9`z^G1516z<BAsxj(Om{E3>yA=0GIwp38@QEr^I8FSd-3-v7mP^JRG8up#yhLgml}U*(<YEhS^vfZ8l=kI8"
    b"E+JgQ)Ww)RPsFGWhAqp~=Cwi{<;#$k3LUIzcje}%A83B9M~q6<U<#4f65lRTdoA~Uw|8;bKJwb{+eaWlvnlJz>4mrd-TqO>Ywz!0"
    b"_SzSn+{w{$X4PcQtfV*T8`3-|cyCJ*i3Hb5uHO(&>P9yA+W#(?F2v<q3PKnUW%}(uf{dQg4yc0%F_pXkG~3t$Vhjdv$~{ad5L1hC"
    b"p{l~%2E|In*Ja?5rUf_ZyA)^$OC^|}I<!(Yo~DT|*5qj7Msmtm7((rZHYDxv%$$k(7|cuIl)vCU6rY4Qod30uq=MCLgh6~poeMCH"
    b"=%Ji=Ss~v*S-=w`VW6BCt)JZkAIrIc_Lmt4!7|<l(cBx{`cV{&;#5inT5@g{^@w=&sM_Gv0!+K-{*9nT@U4WQ`l2|+8u&Nl&+fZ6"
    b"nMgglg-+1LAoA1%g)YWje2)B(n-PsPk3uX&v7<6ljnRgjN@z#V`CDF0e_Y_LJ%TY+LrLz@GCFmT?QB7Uv8nWF%F1xaC8fl6pr*V5"
    b"V?tpDIH<6m@&vbXu%)OKDvyF-NOhH49i{$chH*9lZq%iSqT1ZdDCZ%2_%TOKZR<E5lQy&<+Mpqj@j{EeX&nxyT(HjuE>sjQW(C+d"
    b"C27zquu03$hdx`vYs7=ePxd!Yf>={~6REP)bDQPp31-$zIVk#zc^Hl3Pro=bIDs6D4jDxE!6Hg5h$VR8cBQ$o?4=1@#%;zR6-M6O"
    b"R|>9lZ|7Kslkpv<b}hgplpOle(kYM_qd5H%Ocf8xJ^stp*^er2{p4Q4s5aUlsE`~XQowFd!tc!rdj2MQ!H*hAO#z3WL|?^krf}p9"
    b"zD48~==&_3>N@t3h&gQTr)a`Hsj@t7WnA>4vAf_&GUeKwn%fE$5wkgQQ(1V{`pY7_Qh&>sWu8_XHO{VZYudnctn;|c-cJjdP?QB>"
    b"M$r)pcUai}fdYWp3lx`KL+FFBbs?RZ*`@Gx+V7$@+=w|UIv+L15Z9jH*<1v!8p9sFql{+k1m;SiO?G?@M~7Z897p2T_7?5_#YPkU"
    b"(Q+SZgj`G?1#}S$OD8hz3Ob7Qo}#u|)F`6z8Vjw_t&2~;Og{aB$J`Ai$zvyp`*5<j8&8A9BPNYUmki#QNk4;Zb`;UNk$Xz9Zj!Q#"
    b"4Lk{M`~h0Bm~=ly1Pqc<a#D$~O-|&>q)os@6$pV)*(Whcw2IW!=k+uz6|ZIIWw&|FLez_J$JtBdtathrRlYJ|^IbS4j{i$XQgQVC"
    b"kc5`FtqJgpxabtzJ(xU|<-x^EOkADkArQ|)p(G9`_W`gZTtX6K{#B-M`Dpsb(Gchv2+h#jLNP;?MH`!n@TpZ1krqWc>;i1OI}E#R"
    b"FU*sp4l1CRfFr6v`XC|#w&HkWu8FzP><RF!Gss($wZ#H9zo(qa<ol%6kuKIUC_(<wuLhZL0CGICtt(e}Zn6KATUDOZsdnK1Ngej?"
    b"5>?P2YQ@1Xe>(GIv%`r$rM%osTZR;d!CwGXLnZ;QkQFWZTtvq}rzgG%num_hAub&0=@EwxhR#6E$&(hkE2fwxD(VG=>N6)0v)L<k"
    b"i#EoTr?Pv!wqJ~JBL!B6`<)6l0K_c%^b0=$euwmD2|XKylOeI2HWHwfDBpd+-Nt(>7LGEsExquACM^JafWR2)X2SIF#J1<*-FV<&"
    b"0B@<>opQJ<)oR%}2x)HM6uwt61JouI&SE064g$g^^k*SQFBuI>^g4|E2nnw&3ImDpdjVQ(VSHKcYq3NzozRJ}EZf@9JPXV7yP0cA"
    b"d`Em!7?(#wVwJE}_d$xI=6N&{S&Nd*mAo0jDRi4M=tQXT({xaP*Eo%#&M<`-(w$iRf*K{q%Y_vX<>)Y<JQ?yA)FZ|~P*hbnCA~ng"
    b"1yZ{YS_wl&5Dg_X=miFJB9Fpgx^VgdX5XWvB*@xq(A_G=8rL(;ky-vch=gS?h$NU2<x30<b$aoxd-4`I+K5w|053)+8n6>Z@UD3v"
    b"gFTbshsbpTpcXQB1PJM6fOR_KtemvxeDWipLkjpG6q=P7t&*+qE}~(OLZ?ipK&LSA`xqt)Bq2C#=^`ao>^YlRx=;t1HNB)LD9(}-"
    b"0}5Ztl_+wfQhO+10IMHFDR2e7j`BTjORyYOF%5~ICXo0y03!g$os&!NZSVB*485wZsA|D|k3JN*Jux&BRJ~I8(UC8Y&JK|?C2tFF"
    b"G9$sf4Ga_hJsr`{-L2zyf5tC$`K8(vUv}}Yrgb_&o{_{w30O#v0(7N>=B*{Y8{eJv&mw0(oSe^mtnf7J&mwPtG2;N%pzJg&RrP(l"
    b"va33nYF3ySP@8!F!mZV|wgA83{afw*P3pZ4=Z#jbZ-LWuZh(8@R>U_On769fO}ZGjB478HLD>gseWrD2fWJNUyS4-W)ppGJJX+lO"
    b"s7Ju^6YaZL%>8Bq|D5B277?PmF!!*jH;>Q1#a}0#bNuu6qT9y5@AuE$;<ad^;GX-KvKzKvIGdN#7}eOR%<v?bO$g;({t8cZq&m2G"
    b"PjEZu1pn;(%rytlM%QGgMqvP8KNAdX0H@Q`%BwETZt*@2ipVc%Y=gq@%Cdt#T|T<ENq_6;S%pRc`gnnMTgTd-BJ=McZI`Hy-{lsn"
    b"mDOIU$lX&HUvMC)UJ;mih~0woot6%`R5&j@c$kA6@43<~=5K=Ik9IM2VJ?26GguA%os6b7&W?_pvnbfu5B-?1YKEeY_<@%o_8NEs"
    b"Bvs&7ZXKMRgM9~Uy}^7Ju0I@jWTpLpzut{+Zt?Fi2$zh2M<KnqoXjI1^TwtSg8bkUXrtMUZvlruw1qpRP<Ym*t2HXK&Dze+Op--+"
    b"cIV+k!bdo!U``hV64rq65Wm&cw}$$*rM@*EQ@yV5G-jKPO2udeAFgc0gag}Wyt%dA9P4oKp&gFX5Bs(r)AJOi;0kw=SkyfE^)26y"
    b"JB__M{@kk8(4m!(c&DMh)++KVu&(qq3%{<xuV>&_n|r&zUwaqds<!5jsx5LR?7e-XzJIsh-;Wv%B7+C-yD1=4<lR9JZys)lKn(B3"
    b"-t92TB|);%`(CQjeUz@G(UpNuf~XZi<x4sP<B1xIfTWJ+3?-bDk*VW6^IR2viXFO@EqnXakH#3eBr1#I{6r9()WL!^fKj{+hq7Dh"
    b"$MIq^AJ1g?3p!sGee%aAW8MrHyuKDd<kxq=68;&3R#2Rm_rNIvH2VJT6&)D+i+GM&vkWkQLIFaNeH1YHN$%VeDWhPOnTfykL2hvF"
    b"{P+Wbx|QGL%x}DnFc2Yr=VR>b{c&m$-cXQr2j=nSc0Q$v?b9QVA6b^8qiPMpNf>EW)bBSSC4As73*JI_cS!T{<kR0?z)Rty#+W#%"
    b"?*cqY@!L1IXlkQPff3g;Jqw46$;5%p1Wd+)s1*gjnm;bv0eon`11im=>=p=gZD|c^<^B10C;LwS3BzovmhNLOd6IYPAFu~C`wG9u"
    b"XbBiJh@N@(<AFN;lQFj!!*PiF4JC>6m=8c)j0Gb>N7jP1KUx=RY07;5;LjX%;@gx9OVwg{ylmjd;WSi)3YBonhKUC?9;T9A^l=b6"
    b"%h=F~N-)P=5L=1L={Y82al?41wTFv9+m&u8)AW1)z<F~dFARu;4~CxhQvj*Q%;(UbI{ZnY29T>^fClv-iOd#ap5~#aeo5Ap{o-h&"
    b"LANw0Z4@ie@-`MD#4-^+NtIGsBesDclp@nEkv&P@11BK;yhRD9{l+Pf1yV36rf2PV48Y*@Af9-JY0H?f;C@{|59G<RPa4ChANmo^"
    b"Zx3*Znm?bBtx5(5F#E_9Xf+j5GtquuRjsw(*VXrP48%GS5lK@h^47n*^PT%~ydZ-P_Xd9p{7;tzQ7|bu0nuy{%aYf{7uPRd9CQxb"
    b"mq!=g{^`kK_br;w5dcj-+{5CDl(vVq{X*i}bE+tk2>D9>>TACkn2?;HYO|ySB=M_n{4xX{9fabwxjQ<yyysv|ofU>B*pY<K1xNyp"
    b"#+u^8gcVf3h-Fj1i1A9QOP+?`Cr1zeHtGJJBRj8c;yo2ElF1EM#7&wsBGHbA%D95xUwl+n3Gd)YI}WCc9OJ*VOS~}n5O?$Dnx_l~"
    b"NDXX_g)vw}F=>-iK@2b)v!}gOU5dhoIBU|$7a@h4tID;A98XFmN)n-IHLjH#8u!RBC{4C3ZEe_acUKti4Zkor{FZ`vl|Z|O($|{#"
    b"Dc};Sdo!Jd0VsEF98A_)2A*E&v-1VrapB{l*1%nOFKyoXPwO>cPI*E9`3iyPEhP<+;!1`}z{yD30>-O^_Yb6z3TKoj1&gQxDr^H|"
    b"iwtU@LiuaMCQTxMxSEP?;18fE!j6>EO^{lRmkWzejh8}ACd`A;g1P5vVITNlNH2#KA*@#V>{)Z%?w$|=0LjbX0ng>NjI@j&p=cx2"
    b"5mTWsBQphgh=o{9fMA*M9v}YDYhD>zlVqT%?vH-OFfIE|8&tNa+|)}8S@yR!-hzv|a@$O*fft`SlW63EI~P67@sfz82kU}r>QJgu"
    b"yH4#Ce@L<Bs+n~vxHR*wwkjBb&$2Aqx}fvr%4M;8dgT+*>_n%R(Kd3!{M3m5p?WLEZlN#h?-<k3(_6WAAI8(6spPhi6lfm{u3TQT"
    b"b(vpy6*1DG6SXm6OE4S+$Do=-u2kWyt%t6!2MAc)3i@t5EnvAj|B-b3vL&jAu^H0F={%Y%7)dsqkTpCDF}?o*&UCgoh%hzCY<5@R"
    b"Z&MiZV02UBfLFmVv4uQ7J?I>5kTE2(w2tJx(Vb@KTy)MaoU`@?Q2i5`!ZZpn{+wjzIT)0*ihO|8pn$R{0M*#$T3DNjmhtWxdcyXG"
    b"%rTK+Q7yxH^xd=O_fr6ckiMVRwzj^Xx`Z6)0{8%{hN*b#(qxY~F|-hnz!RB3U}8M*jRJ}O2BUO{iIrNKR6(Jwk%<K255{|`jS%mN"
    b"&({km#-HCad#@Kr7=A9%_alm0Qm8dZl;nRfK9=@?e*=?Rt5@hB`b{&xRdO1-9s@s6lxo3$)dW->i_%a0)!b4IH8@^+O}cprV+NH$"
    b"BE154_vD~~ndtAw!Gm@WI}4M1>GAD&L|51XEuGCxr%rE>7ko-$|LPvH`06ov^^m$vB|{dm{Fx9bgis~thVz!;yk0$Gqm7C+JsBr&"
    b"c*5KbyKG2Mcmz_^sBpvyO!?r*juz@LKh@n#pt5YUfV(C2kFD9A2DC`6HaOygaI}1cN3~jQCHxv+Ic+tq1)+gQ_V>m>8Gr`b7<Qmj"
    b")%tGE5X@$F2zQ$JPs26}m@zSmdR>fSSB;`-Sr}2T@VL3T3p@LX{}7IBZZ?Zw<P6;GRg;u<_|HzoTHGE8Aq%JqGl+rdsx@<sC_00N"
    b"VV3wgi2Jqr77YdvMvS3|h_-_Rqc0TQh#Bc>EsLZ80uKr7$^FvyEwhpg0$P8GSVkMGx?6&_)$dxZ4jUVuIvdVo(I}U7<s_u}0yhLj"
    b"AtHqN0<bJ+kEMrDYowzGS))-T{jQQ$5J*td+7~zm1a9p%lYN=)U4wqE+>ZsMdW8A4?QCl?rd6poFpC?LE2MD<y_Vfx$hSR89FKA3"
    b">r6IwD~gb;-oJ$!cBs0;WSh4Hq7AmX10WiVH9)a(f)GWk_E~~0pf;R{)l+ZEj_g<hiKP0`+{Vp~sWNuz8JA-^#j+qqK3W!G?TWbB"
    b"1Zq^@DPB?eER~HgnREeBZ^MZY3k3i~Pz!au(Td-!F5cIQ_m>wZGgmx!vtvRH5Yuf~hFyTd1+AMFSxchr5tO5f+*WphZuHVOt4jCv"
    b"(*0$n5ebpE!R3Ck2l!Hp#4}T9R$yQVy}DIWJP%G+wVLfof*?_PLU|miNBvdPj_gvlkAqu(It|duleTu|eK@}*Te|8_O#&fu%$ozy"
    b"R)1O(gtoC`+b6QAKOilmRm72T138Fg)~fE&YTi7rR&9^DkY%;*?yrDhx-N+?ud2z{8j2!fF^oFMVFB9nl&xT&g*6##C*PpY!ezHG"
    b"|4_d8kmsQMjIhV^@q7{#q_MB_x4-_A^d;UQb44LEkO>&R6q#}`S`4RnbkhP+5Z(pz=&9fWsjfWkZdKAH0Etmnf%5~|lb!8~Rgham"
    b"L7{)sI%xO4PQB-ACv*!gxGxVwy5+zNo0~9jE-`0SwUUtyXA4+}lzX=p!Ml*IK-O+8r3+5aniP$!A(GM5ScUk^d7rp9$HZHQe-5VX"
    b"M`jdN^KT8HtlUl6F>px<mgOxaDB0x?<3T<QRe~*Ytz{B3|9$|hf8b%t5xY=~u9bmBDxL!sz^V9g5iEl8pYY%GWO$SC#=9NIXcdcw"
    b"dDrRJemrLzZ+j<&V>&BeEbkFKrD*m7G%2<(o`<<Ihu+O%obFy9=Gen@a_;M|gQqie<NnGOQA9n`uK>oj+*j%CfDy97K?wD}Irc!b"
    b"?_6}eZ@MQ3r{Boh!vN@g_>`(gX^{&}8K~5oE$(KXk5@I;g4LuXy7#8%7Ld;)toHCy%b#Q>pKk%ZJIikHBFw>vHHSf%eu-`!ZujKy"
    b"6tBr7nPGnk&I367^vfN{r=NatzI4v^-#CLYx}EPiZ^rY{V){sw=t~MWgm0kOo^y72bOw8vov~jXr)Sh?^37?xci^4%PSIlkld2zn"
    b"qyGZ9E$P$UdEY(goa}d6q++2MU(oX4X)p<5ObqhrmuQS?08Ftkoi1X^aAv?SY0%Rog?jZ(yLW=U;<Oktmkn8EAp*hJaG)orCr;<v"
    b"Pe1QpUbNpFb%ZfE`{#TqosKY!7iKJzBzZE1x$zf@W-px;QAcFy-2<9`;HXIZus|vj|5^7miHOTFB~+GyZf)NYDFZf97l8>2986ds"
    b"@(*MvztIJ#T@g{-@$z>u9mC$IA?`UMJbDYG5SE;acjw#ntvdXw!LPIZ<LXWm-!**b1H~1`9|M>gyk<W?>pJHb+ZABz<3*qDwU_il"
    b"-EvRDfj@D=g(G~C7J>8b;^OQapwi0R<LZxaj%R*^`9Vw05B{A$j@hr;@Z7RAvjw9<Ob^k_aSp}jI9vdJ*n~HFerD(EaR|@vurS`3"
    b"-}%!Y7d|>K^d}*I)8lx1q$m~|YIa9JL;uIQ2(W|v{phCkrq_M@?xN&81bBhka;KOw2d}PQzWe~=zlpOKiNInU5o{f5i$TN5%ulb}"
    b"{*8N0O^j~x!@P{(m~I(|G<HsQr>J#98(DubpNG@*(2!v%!75EAc$Gk1IcuN5etn}2)H<3s49^^n0LNhyTL#$v&B}2(e9&VR)C2<r"
    b"_w#yltJ$PzJoF9^MEUOFc138SD42|cQ41|Ckge$tTd;hrEN;2zSzcRKJ3Gs``feXD?$M#cA3nBFe1I=ctzC1f<*An9A4S&P7S7)x"
    b"ssQC(NSZa{f@RDfik?rCmWw7!)MTw8nk=BgW>+JOH2XSmhGGFvB^f&UPPAM!7D{h9u@}Ue%G1V0RcpzSJ3vea!}5Wf#;JW+0qRZr"
    b"WZ$7U7M&vp7~y|)=&X9vy*Ru)`IgQoV3(DHw&bB7aSnFvD|UQ&(K%S7J2RNfoGAia>(_$Xj+|)J1JFcoo7MGsV*?6pV%08(f?`v+"
    b"cmVzBvVGJ&?0)*$Ic{Hk`nlKb9J%RMVRxMN+9z*2mLX=5aaWC23|C+vbt4R6<Jl37wznLj#HFg1Aw^VPj(pAZ3JdZgDnsA?pa0{("
    b"{wK%Te|OqF@AlMMN-hjmCPe28JSU17OcbrLMkRgpXPf%l|NfseZ0VdhN8Pt4>89Afa%o#TtDC|UW)u*~DI9h7FD`qXVyYd<;;-Ej"
    b"F^c+9sn+CbrOGY?yqk$KMQrH6pWgd1H?mLP3-kicjPY=O+p1O3!JiH@R9`7H$)}FS=N4*Cu=e~GxZx?rs7uSCdOvapP%jygUbKoF"
    b";wTGABsmL#^}^b9ypiDl2y=Tt6xJL=<`XXFh%vB3xB9ha9esVoWLbO2sN%Ft%n`Hfo}GTv={cu|hZ0-n;myq?U@74lT_lRp+^W|b"
    b"wT$Sabz>E6A3ZQhR^1f@TH$&7a{ux~-?e!58ANuyPA4=N<2m{>&eYqg*V6bQdz7WF0y#1iC*9@4?*6+jO!EG_cJJ+{pP}B4=yEX^"
    b"=$1w_fxlhjWQJ09%Gi|0a&rkGf!b&a4GgN#0sX7sQBy<&vx}0iH)%D*K~dXjRJV5B<>a!KZW^O;2iDc*&d_1}>F0}1_vAvXb5A=;"
    b"bAhcwF;vXtw<?Z(l+T3pv`2#4!Ka^(+r1twA8cYi5Az`BO++<~TzJpDq%-YV5PkZ;P(>B9IV+h0=%NMphLI@`w2d!NWrt(`W*Wxx"
    b"@gQCU$+XfdkPTLAI}h13C`f_Ym**W|t9qR?nDI`E4&j{6`~_x7SR2=Ju{_=IIj*y85KT@vQxZ1%`!`3i6!iwlGUe~t;&JbN2jpXp"
    b"Feh83%&<@1U34GRYrlV+oo~-hdl$|{ubng*Jfe#_EhWW{{VlBygZ|>ix@A&}yWhgpWf&Q`QW2ZFqQ~=#^S6%H#xkCI$t=9-b=qHp"
    b"?4WQf;Nd3<;b+XjR(cM!sG0YYnLeLm(vbIl#Ku}JH{DUK66NOPY90J)b{=H|06WGQgDp#Y>GPF&kE+C_ieIf$c4AE(0n;8tb4`2}"
    b";`{O*J_|20l~GY!a9{UGFYpyvFH#&YN?Wj(w=9LCMjHo#&|<G5i(F8ri2aZp$^i3G-@tJrQc`ki6gWb?DTbMqjJ7P25!SWL){3rV"
    b"q?ma)(|dqWY`i`cvk?C$JDab#p&4w8Pe1R&x#^sAPMx>#pYYW{)Uk@~t5pC5wcR;K%QolJ|Atp;Vy`#$>Q1vk580i1H=pN90Vf5w"
    b"A(E(>aQnimjFG;H`cNUBKr1UbPm4H$@{N3I=$9Imt=(ouy~}2Oh8BSl#a!X^bQzZ-8XzI1aL61)2ROea+-XKzV$?xhwLgU;8tb8n"
    b"T0_)ltUx+YsUm-(#FeGskm``F$&S)a2rR+nCBBCjmQOS1pu<Lx{16q}2baXPbx+=RFOW@JwHUetAo@J4jkYP$qR?vW!!Z#~{FqsG"
    b"snu9_QX0*Mm=?qhH7~o>TCKWlUPP4BfloJ})&*0u)xaE`JYSk5_v<7}C77C1lbwp3J<hwt#Utg@FM+86m*%Uum|udd5{>UDS0oM)"
    b"7f;Lo9*;Te#PohV|MW}QxrqF+xD~-0luhzq+@rXLKQ8<UY3s{5V^*Ac$w3QmV0;vD)Pz1*ql{)w(zKnD3Wlo2J0D{_6&`iVG6Ois"
    b"J*U3YAd=K<0L7dG^S-H5DbyN|1opb?u9sWgDsR^t&WCq@254Km<z~f!uLX`oT+HWa^d4t*kV)C`Fj(gdO0;v564rIw7X)LIY<UOh"
    b"Nm*1$45mEuZ!ik8mZCe2VKF7bb+fx2W&<yU-hKL~i_WqWCA+@qQ+O~m&U<Q5@HMq&ZJV|AwUScd$BXF)^6C%*o}8JA0n<D$(^p7?"
    b"q33g}tfPeoa#LG3V70EP`;E@6LZlHE-Ub@iN1sbW2f`Ypbf#<S+X^K*mg)Zo?tg#1O8|jf$DNbQb8$l}vFr5GIX*r3^k0q$xvFa;"
    b"SIx$$Qe^4LI2PRA5q#^1kD__OOek);TCEOiLxY=Mi&(_uaAGhNwOVs~YnLSwc&A@jeLkYkng@qXsVXnA%$u#Xz*+DE4c+-#EuKGN"
    b"gmobH>*o4kVUx#*@yu=HL@mK`mOZzYkSz|v1;|JneBroJP3%CZ<dEJDCRsC#44~Hn3C^k4U!?%qK$tlDxBvV<JAeDn|J9lL_v4!d"
    b"h%Dk@apYMXF7Bf-My8{%a>OmB_~9(_lF4Y!QLozlpP=3U1%3137}nbT^z-1>pW&q}#v7JT&zw8F>Xttbx5Qn!deFox@@0L~&MLIy"
    b"@qrs!eV3#pri59qHg)<eAg#F7M5hA%62PdIe}0iUQ{WrNimYmru4MUK5v!TUeu;{B83a7?N&Cn-_}gFqxeZ^wJ6}q;mdIH`yP?7E"
    b"(EbWA9XIwhrQ?AoOEep4aSKY5!^tz|hRQ!{+af?X9c}_aa4(Q|mXIt;3-|NEFsKIWQNtX~Mw$>ZbzB2pmKg3971r)D*9sdUq?ie$"
    b"^lrJsaZLFj%!vglB9vFk=k&erN7}fhEktUL%H$<vfwU$=mx8vwQX(HlVk!E>U6EZ+`W6TC{Q7hM#!FyGV;$rC^LGc^!_ks)q+kdG"
    b"FAawELLeVNr`J2}nGkvzu06l{>DOl6i%whHCL_$9v5ww~3$E7WTkg7<<}d(^Wm2xyHrkg5f|MVlwG%K>;^*Pfr~k754y2+@r*m@A"
    b"`}8yF`#=4>|E_(uT5x-wN=Wty)9AeK^v=7dCrj_!H1ilV<>HAVuL2D68OKSA0%~cF;RRc0tR0}4TzMKkU{<YpG{T<+_ltLXUmWj!"
    b"ajy3cO@H01pQ!G~Yv<}G0uSGQ5)FL(e(I(NlNiCuOlz9Itq263DT?lrXxwLUs7{&HW}aPb)Uo3A8oN-C9bsFRkF!i0F+3;{D>1Da"
    b"X&Fxgk;~9g33-kB!{CvsZ&U|>031%=ExSd-RURipLHf$s+OiE_1B=<);Ft!KrO0U8TV<OCqbwZ<0gqrE`jjQe3b{D{kS8tAyx<Yd"
    b"JIBiK4Sr)_FW~`Qa_FK2OQyY+$>30t4>*nm9OvyNszrVhfXbeS5r{qSBRnIR9}RoLj3sc&B8=i_!NMSAQC{%UAf8+}fL<-Jq(GI8"
    b"HZg|5gg6AKiS>0=iP=N7zO~yJxb|)-tB7S*2uaTj-PuVV%;)OXSa#cKR<~-o-LxA^=oi`PUeb;D`6-B}7o8KNY<aNFtMhew415nQ"
    b"hq0~DJzR%w?kl`Fq26LNh<B&Gq*tm~l0O>?mv8;a95Zvr;dBY4H%F&`x&)b<F7RYFNd;pzumhK_7)jc2(<!2bvCi&7cS*x|!++|W"
    b"e|K{64yLaAr^`;xK-Opr%_L@iG#>+jT+$@kTL@F&vv%*I+c`obv3=m)&wqW}F{XdRJeErurW}Ip{fq8lf<idGwoF?Br>IIt8A7z*"
    b"u9%)Bt#^(NH{W%>r8r{C#%qpkj3lmee&MM&{9kuZ4$hagbK;P3fet(E?P^po3_XBF!Qbu6i+8}Zkd0*OluqnD(mNHo9>atLJ-k#?"
    b"S;vYIhNKmy0Gy>>&oyN)kRsS)%t;kv)+lkJxY{+gn{vIqi_uHYReMbEX<rPD8*=%ST_7@KMB9|5<OiBj#95l-;++1E7mgOtCq)yk"
    b"_L^JQP7cAKmCFKE*yC9ChzyM+kf3N(&s_AUmJnu$q(M04mi9@i+tp$TyA@t4q&azEaMq$wI{9sxj!Fg^icEFc60<0{ABPK(3DD}o"
    b"WnmU=#afwIJm~%|z}rLPD1a&%AC~#jGJfj|^j6EZngD&s*?nmnL0HDrr3ilPp6^BvO4*K<EM1h7@XT&1!{9TZHv6A`KIo94o3ggH"
    b"AS`C6T+hEzRnZ(&*gs_igp?CxkoFDtI|ZR7g7szM3_6QG{WAFU%MdT#fcnh+MP#_YWam#}w%t*1IfmF#uJ9|CqnO!YdaNnlwDz!4"
    b"zh$49X#SH+x1S&*4%|I9xp0{f@6qiQ4o*#ci8?2I392>sV?JQsD@-Vsl(KJ}<=DvVk2tUjIvZ4^9h8fcn#UUeL47VFl5zXH2jUGN"
    b"(}K{9lU;xMg)V!CJ{&U>Oz=2Gr?2*Tf`2q2@?O|Ry>(0FR1%R?&O^qq-_!X~k$bCMY?|bM_St7gp+9sm^_<A4Lu}t0&clJSAtM21"
    b"<aoFZCt~!%b5MnG!jF-M1wZWdOi7op7x&d&$$A!6q?;0dv@K1-q*FLOr*u0d=RFFJ;(L;in$o;LS-YH_NT(d*m1cx|-++x-#N^sZ"
    b"JOFSi0HkPJxg3XT49zrKn2$B*X*{2kywvt$(n;E2(Q}Hf_Llx{<WK#Z9MN-kyv5pEiXrx6C|P0BKN5gFr;Z+rgV@<20Kr^lW)dlv"
    b"VmMRC($%RvRx6bqySu3Ln3aC9`=`feM;&Arp%yx#mdo&E>+tYUg!Bcd!lf8pZ2bl7oGB9<N_aW=aWRgU`f5s%pHpH+!4KhrFEudz"
    b"hqOLHKinw#^zU;_>IxKK0b(iksIl8@W)zTr59exYNIQ$!VwT{X2biS`wkhBSvS}N7F6*=XFJaaE=?7;p2{5MFcy17x$bXPZLeuz@"
    b"!lIGFb37|#lm$@DLKD`DgpjjJL_EYA(7Cdh&7$$0!HJ|NN<PbwN})G}Zlb0XFkd8iga^<p9V15W$jW0{aN^0q#AFF+EVv8!eH%Q="
    b"yzV6@DBqMVc!D39`<->3&@x)h71P~Rsu!YZu{M960HBiDuhT)mTG|$q@y!&lI$UsaO67elj%P{*4@l1TM2<)y=VlIw1oXNmfw7Li"
    b"`5eeaCpjr4t6RPmsoL+`Cl`*nIW*0aoaN;^GVQEjk@?cfG{im2$wWz=*U@xjX(u~U>;W+xET*~*9UGfjH%vw<U8<<F(`#~Ar{!c9"
    b"2f(laUTh#@`S(7F53pzBV0jO+hnc<!#M33Kid{i`D!9^<Bwr~YGy=}6tZvkGW&^wCaSeK(kZ8l1<o_ddKr<%J`5NK5>`x|(I}RwJ"
    b"A;)tU#oUq4M4N;jK<6-XVH}G%ASNQ^>4=s|pBZYe_n*{Ksnf=eM$|L0Z}t*eU?|2~Ur_eW!V(Qwiku0;nefn7!ntI!<lKDv7p+fw"
    b"Qa5LG#3ZJFN7*Okz_gyC>o;IDlNX)92~F}Qa-wje2%E3zDy&Z3npoP+ku5FnFu`XOP?Ao-=sR(U#=uk#SWO=VBp71)V2p}1bpD~c"
    b"|BRkwHy^i%9Q6%l8^%;2(cO4DMh6~;&YvM5$qLR&xuZE;`_nIgIa98ld--Bv*OsByD)d^7Vrkd0zdMeR<C?@VkOL@!k47$69AZfd"
    b"WBNKAW009LM!oXyfr81`B05QnHT4vJqLo-y(MUN&kc@4SJ*ONoMMz9QoCE#`tsUL+4>1LK$CmIOIBs1P+zSHu59g;e#Ft#Ac%9+j"
    b"W%q0$#`C#qzS@@Z0wM|}C1T||zs#s-@Zpu)$1rzZk{r3En{8NYh{OgQAo^OiX{^3ck2D}jie^eh%ia?>2j$`7ZWb39IJ&8!vJ<Vl"
    b"VKzZd_WXD-9t#UnjC=n*&Mfpf9FC_qEq5^=ZS2@IQ<{u?q1G~(iZDoMkjY1!nIIcKOEfTRYh4(RsLec1TkS8y8+5(R^@pYRo7o*D"
    b"yioUa0xcwMQ$0kw2!a|+oWfzVxO}T+r8~}q%wxgH@<7@NfvOs%ScA%i-1NM62?R}dMsnoL)nu^K4<B()KLznL#MDIdU=c~xDelE6"
    b"&sy2-0v7>%7>u8L&}vo6Fm9*Np7}5x8?|z!2n#b?jAQ5Q>8$Jgce-tm4rxDt1BDx2#B&GEU<V172w=r|<q)Gk{esp*7*DE1*}viB"
    b"#2a2`fC=N+cg7|{nsc3=IB(43NNLVYejGEVp(rY@7DNW)iE|&zHG=bI{^?&~+zynQz`oG09~cod9KewJt@TuzDF%k(<rQSc1#|=5"
    b"bG&H~Qs#Ftq5*X`C}1lkF}xOyIWy>DR{u-!V$%C3_b|XjAWM&e{o8OHkBL=J>BAR}c`VUQPCtzNISTU6cKtGri9@|9J}LTRBfr|S"
    b"KV-^ET1Q4m3Lb~CY6>u!Go}VbaVU)kzp*K?1A!?7+$w0(B3ghM{*5ghON9weJ(@7Q!oY3g5$wLeDc=T<^7w_;;MZ?#?E)`WF)E=5"
    b"q8Kyam+7P1erz-9)4hPiq2wgYAh1+eTQrI7`5b5ytr`Wv!*t{b7Pw4l$pO>xr85izzGoAJm<%A=$A)5YDZf^5afL96*=&KcS27Qp"
    b";!0(Nkaam?qU=~|iwKp(5Xt9M*s=4lV1U1pxy#+prhv+O`<R<mZ6X!Ka}gL07}El}Q&4w-#ngs2wrgr<b@%ms^bGX*^_(A?!kQdb"
    b"`p}$_K^v)6J&XnDeB~Uszx58k@!ouQ(K*l4T_$pJfg)SsDdxv9-C9q^cfiCsJI?VqOs$s;3p;~z0nnZ^lB9}EN1@KDqQw*9ewm~*"
    b"kNBZ+Fr=+O;4JK2`uYd?s#$UrEvuofgS_be77$=E?w9$QXbs86aC`#<Wu<PsbGH8{F=U)0L}z3zGwAfCxRGhOuW<BNE;s02=QSYr"
    b"6EtvMZ4z)``esqE03j4M&TIiJEw)~5QpncL#4p$I%8j#{<3h5sB}Xy2Uk6XmV{vg0$#H8u?kfw2o1%bx%u0Mk8}GS~p||O}Tu=6v"
    b"#`WhI#tcC29}n56Z2A6BC4b#MkteoL^B;;}yYXU1QEY)Z{PZs?_RP$G!WqKrQ`MK;-NTp(WmC8-faGH@Mt~PHO-c~~=npORI6=!b"
    b"2YVDq!shrC%>4$CfHH&vQ~3*UldSqA$MIn9B)`%`V<hL`YOhI&)cTbD?)%3|_4~(a(?!*+9C*t){H9u~d4PBx?<z}7f28asNofS1"
    b";~}q!HBptp@fPHy<ti<q_9@pwJ0A_Kh|%lCz;p&J?$O)Ju6NNr?)1F#{q|8O2WsXTTv>}QFHZv*g)4w+^iUyF{_yg2$|mf*+iN-_"
    b"_mA4==UqH2h5HF!Wq03nzU2#S(=En;tBL4T*<TEk;J;<(EDCQT{|?T23LA}59flz&sjF;Mj+K{c$IPaZyC)2)csiB0*8%b$M!bV#"
    b"^43HZ;?zNXSviHTBJGU8*oMGZK*;YaZWbB660TcI$3i;WmLp%v-UwNW<po=7Vn=ID+<1nSn_ey7J}c=?9zx++g6Jbp$zgCm9t7_7"
    b"E7#dn4>>ooe3fSxWm|fJzu((;u-!1a!*iK=Ku*?+3fIRHn&5_mc`%RNFA92-B=Cx~zSkxF4IUS8mM`mpu+B0WMhZtR@B;Y;Ef_W8"
    b"Bc9{}>w{7vg`#nWisil*W|A<OMNA8M^g!Bt4q_txLIHId0sT#Qw1PDKy=dcdnunS^UjIaK`pR)PlIQVaG#WpOc-?E!z>z8YJ3kSi"
    b"&qM>CU4PsVPZ%^jz$?2R$}Su8Pyas0l#P;+koX<D>(E1CETnbb%A8s&k3@id!er4w(F@uY*iGI{7;}biWLnNoYWhD~dWb1iwSIVH"
    b"t>*#8*!U95Ov(WbLZI#OECeh?7VK|-{b%OXm1svN4(y>396G^tkiA*JPkxHDEVtf8_WvfLi%WHq;kK5>Q3HA<^pmu|*#MX|(qslT"
    b"2<CI4U0S+&W`YBe(_j{bc<-<2LXlVq(-LU8&>zn+3xI#eEB3da|AjIez_v`QdX1Gx(EJbNx>8NMw&eE@v%17+(Sr7+7^VOi!*Ps8"
    b"X+u~Me-?fEx7fKS#q*xS8E0Zg-bxeaI2@07g@766IkN0O3mMcHd)hM6zK9I{NjGFkwDc<|mLQ|ZfDqmz@j~}-51ODuW1Z7BWmjpu"
    b"&QM&TocRqj@wo){ccGn9V~0*h`Y{h!dk?bNbP#ytpZdI0-BECbxudjpYzb>eC4H;YRf*x8l+#;>;3=C9)mhxTgNaXDH-9L=yQKHO"
    b"7HJE&XF@5~I?TU++#bQ6wIJ`WK6BF=8A4<DQLjCh7eMXd|KHG(mDLg{N!ZBu0Wpz6oZJjS*y@!?0_GdW%A+_FDIn%&*Lxtcd<1-u"
    b"M|p6A6fVY7Qhr~H=p)V6FP4(q@<c_H9DjtYTEZI5(P15b9J`(aUC-w-Ll3l1ClCTIp-QMEt^mSC!qS$>KJz{pBx-tT(`&oIU25T-"
    b"EoHazHZW^F3)rRhAPQcdJ$QD_B$aAU#<;-D`OEWg5Tc$4R)^0)(xHe`FR&#TQlQtf`N%P8rd73A>;B%(2a2ObPDgBy^-WIG_amI8"
    b"!E!@>6U=p|OHt6{%K_*I=@k=yUGshU0r#R8JdWcz5J#KF(JT){IcrQ|DCxPN2z3+A=pf*3zgPkoV_MLc6daj3a9^cMlII8S<9$q5"
    b"I355GwGju=*kJkvgd|m9W2f@i*xkw&k+}jJm>|2pTgenyk}Od6Gx7mOAWh*@V^tBNDL#?%ygTPXXo)#6SkyYf-5y(*${|U2lNTsU"
    b"HTiZtf4Ar-vq!9?)I61(E}+2x%>wB;UfKxeGS>a@g1GE1&or~Tx9M;$6B)Ws#G#WtPNHaOft=&~uyXkqoz`qemZ)#lB+^l}z69Qi"
    b"2yc`A^6*e<MvN+Euo70OVt%)i_A$nwA@zh5+xS*oudO<Rl(C>k`6plPoDkhg@rbHr!+cTK`Khpqa%Ic_-PC}J?L(_2(qU*3P8$td"
    b"^eHnW>PpnnCd?NO;#!Cy4R6d1D#}`;44G)Dhe~AoQgVCG&_x<D#(ZM@fo;R*8fS6~rg*SL@!$UXe_GEjHU@D;0yt!$g8AS!x!Dmf"
    b"%&rW>hbgk6>At{R#R10X1th=(UJ?(o$2#7!a%sz<u8rv2u#(aYKrFnO#Y#uqPeXUmQ->Qg!sTe)QI?Ut4w>u$Pc^tL&^^`iKAwbk"
    b">`$_ohY`xt>-9|sagn~Fc_s8oOBc`7{$ya>`O^i^)?t9*!RWOA2}hIG^B8y_SJq8TgXAN5M5@a}nwm7B7a{Tlnj^0@nBxs-jJ5@M"
    b"^%i3?IEl=^F2_OwTpx3k+-qS(N7?O?5q@TM;4CppItV6x`%6W~_=_r}wy1XD$`i}{5ZheIs7D%FVabOu`hYr-b?x{mdu(~Om=}aC"
    b"mm6X%b_pGXORLd+5+Z4-&3zU+C5WXsdxBlmi1IDokpej{U(mP099Lo9;vvCW_~_xyf$i9(%$TAii))&r%#8lwb_}9A0?PKA`zenA"
    b"SP0}GTKaIHPu?_q@W*Mck-8#TzqNSSOm)C<5|srQ-N~M>cr6^RP0J^63zd7Yo~u-QN$9JeJ`<LgLZ$f`0>dfMefU0O+r7_<?D_Lq"
    b"@6#`F;4eP===_95QIGu-Pn=B~EP6;IwRcQ)&fF<X<Un}A{zcrTCVX&<7G(%&U1YeMf;3YtWh@Yv%#t){q(sTwP>cWA>-eLf)epmo"
    b"=oFnBZj7<R68l`YSQNetNf99MAXo!~+=63#E1S;UT(;A%*&Pd76Fyk1PRN~9VK<B}E~Ru}8cYw{!sm(pJb>Su<PDPxQ4H|P<t1{j"
    b"OY(snO7dhjfFH|PT3K-vQ0rb6MDh-SS=Jgq(i04(Wd(j2VHUdYJH5A<#8?YWP3pY&?W69&r=OKEjJaSw+5P8qCDTd|0}oF2l(8-_"
    b"si>do9=G>P&VA&MS$dLrmA`b_2m6{S5c_G{R7wewqcU7FV)pT`-hFg#rB1RXg=PFdOqpuN^-F*7w8tY)(A6+<uGWwXu5;my(AyZ<"
    b"GuYY$JAX`~tENzrH6ThA&y_;bpFDyEG!^}$sdL4TPGU4w#LJyoh&Lx?M;a%Sk-Bbb6QxZRjP^|4Em0^C5)GJ-XP%9Gw3$MFRK|;}"
    b"<HKoQiBXEBvrjPIilACAG5%7Eyv_}uh3}LeRM>e5J?}UXma|C+&a{25*|p#OOxiazVahs<BIlGDJx8*WOsMyhfeKr@tX<!ai(nCy"
    b"J9o2r+C<ck6K;_@#fj>-w`>{h6^CT_*yXsT<onDm(~qvB>bIEf$N-Se-~Ref(sg_o#KM0eW)Gja2&{xE8&-^tV-ii*3Y(;dD_RmM"
    b"Ddig~!&oF{ka3;_i3;(wqs^L<n>nk7-d4RwV<mX`E{x~LSwFvLg+0?3>Q@_a@J*5m#8kNRKghUjVLas6Y|E;nY4CXZ16rpjAfBJG"
    b"iPY;PNR^o)bN$#>KrP;0Iu@4^K8a1xFwp+#`GM`4&N8vYKH_-<&5%WS{sgae>1AF+CjCYeV~(0Kod;9ocIj>(nFVEARMI?l3HQ*~"
    b"1`gq+w@nJe-=Mb=nJIE*E!;r+nDCjvefqa~Kn_mmp9i=e1p}JT1?FO3=cdUjcj6}>bMxKcZ1enkMQK`R`IiI&UDh?tNYxCz=JBcY"
    b"E6h&wC*0DB=WX=W3nXk6mNQx=y~r9+WG5oOE6dgcucx2W6TSm~UhB)|89!O~ipwd6)IrDNp+m$`xD=3wZ7%nby(G<VHwxIdf{K$&"
    b"84Oj#f|3PP`WfG@u3%@4<C^^fq)7&x%WP@+ZTF0NGbKZ)l%Ir+t^6%ll1A@V-Po#vYtUnJ$jdl^{JTyA&Z_I&WFa$*fxX`-(vnI+"
    b"A+$Ayhy2KFu0NRsRSS=d<4eey+wBLB(vAQgd?ficyX&CRQTxqWW{BE}MsZ|bQJ*Z~VdQ6>FfsD;TMiJ5O&iRL^pf6_tZ0lzcBG1D"
    b"=5v8ohvX@$1vV1)64ony3ZG9&BPuBk@ZTkLh*2rU-z#R4b0p=;>qM<u#`ekyi=7h-f{KGEi%PYrh%F&GzfyAa7|wFksJT>q8C_RY"
    b"HD037AB7Ltg$T_n3iXPG6}$7}4>0vr=k;qWZNs1fvZKhiPN?u-9QixK-$mz-1SAKEP#+5L>ow=46+V7M0$O(ak-$;NjjyQw9{u~O"
    b"+Pp5pnqZW?0-Udn`nC%^3kQUAzppqh#a}f$%Y75#q&?dqW#d@ZJTxqNP_I3w2hqAcNTHpndm+upXukKl+WhD^KT&Vf622bQDS<<V"
    b"4SC#mPIGPngT!(mLm;WRsr^Veilj|t#ZWQHAV;^Lot$kCGvQIbTuO--&gUWKf|XTKO^_?ta1y|j<(h=2r{r5wzi+G0-B<!*NsMM|"
    b"r(DbeDWf+b(Q#KBbJ{xRw%MQ!s4C3qBC^BD7v;%s2Tdeq`NBL>20CR*9#V&-9&FHzEs)XWJgoWK|N4K+lWU!6Ogcb`fq$1i;66c+"
    b"uu--@IzJ@<$>gDc4HYf>X3aeVM_lV}EE3-kSiExwX3ScDqnfkiT0ui&3cyy@pbd#>-qtCM$zw9*R+{+vrGCp8A&P&`+ME8>UafZh"
    b"tG8x<RrP0YOA*J&aW)(+mCCQ}ANj#x24IdF7l!jRtc1@<GAPPKJDC67<Tj)-Hd(kFQx0A_VjGas7xZ;}ChuXh_0uq#yL45#&X$s_"
    b"6HW~Vl(w-|>fLixr<ih2pNbsRTZMKxrE{<>vsPN#%$yZV=e&8|#M=qBEwzf&0aBuB59LNo8`UErC|93mdgu#V>|lByKH(RP-q$_#"
    b"s%V01kHMHI5c1XA-YkgF#mb}f%%)+1@g}wUY(-L%HbTilOE}uBa9I*k_^X?lI0gd+$l)PRgUiQBkTrF-PZ?^C(U-`N{JT&8Hje^w"
    b"-$Bovf13nJ9)k3>B2Am>5IaU<Sn3af?G`92R2?3*&)+%SlZ#I8po=jE$v`@-B9Mwq@~)rV;=ib$o!vgg^aaH$(s(Y__gikmXw-6$"
    b"7OSP-AZUFEp7Qq*Jt~VlW^Ac3mo~#iY0-hTm&OG_Ppw3X(qWdI!u&%Sx4~0M=H4t8ZNM<7;rwYfp58dVli12TcNpA?dqMUGxCuAq"
    b"mEk-JCyBTPBL%GH=HYw%bf@=_-U4nMZrLK1WwW+eZNpvanQMjHw86Ef2Y3!_6&vSrhKPC)K9ElTh)u`bo=C+h=@NYVf1CT(?ZlC!"
    b"!T<dfnwe80Xv?-FF2=5+&SH#hy0CEpu1mW;IzkAeG9U_p3)f7av#+s_@crL6_}*lnWFsO|QtAq>?%CNor`xuanaYfajEsnk%exz+"
    b"g&UeUkY||-n=<Lp?!y1kI5%+)mc(g(`LASqoGr~1K9C&$hwRiDpb5asjww1<?&Jl=a{vhL>xKAB<^bV0P}Jg{R(w^?-Ia2m1&o5|"
    b"B3;0Lv4R%z9vlT1r|67f&Kv}`+%sngYPr8aJq$S1UCtcSj>#P&CQ^vxh4zlvahG`<CXYVA?@p&4zaD2rTKWAx9(GTT$xlCKnZ)sS"
    b"7Aqq;I^8wqj6?l+X<C-M98naD5MvZ3@J;>Dp8?EWGGjC29L<ADa|hu!!9=k@0@v}=GmGZ29N-99Qsm5ivJ0XD#5^Q;M`9wmUDJBf"
    b"-j4E}7(EQ1$%rL<i8W((mwhc;S2joJj9wU~Q5e%vB~nsFsf9`C_GlNmV$72tNR$8m-zz#|Y1H4*>b#SZ8jPB?Nuyv&;l`=aJ#k4c"
    b"6<wT(=a?Fp`|B>7v&TxZ(_KCAsk!AWB1K&N4@csav*|3s*8rf~xUZyQGF7c8y^``-Fq~Hyy61D?P(I>m-iiHEjTw76bWN;@{qJMK"
    b"c_LVBtA@f?WUQDpp15xwIo@JwJ{uP3vhhhr8vegGd<S1OJS(mE6+gkzm6)y&cPUR9r{=Kd+`sULW=WbBz@!9oV!yBp3bf^{K#=qb"
    b"VpDOA(S<D*Gm6MWmsj|`Al`>4k<TUdPI0Pf;Bq~@^P{`4V121ZwGa{+XpscGBz4q@>4mN>@w;*#xcDv!PquvYp>RF4ABV%h8%4^7"
    b"o1bkD<ocV5yK*TRM1hj2QO_|&>DJ|&o2%3S402HR2ce$_-(7cB&@r4Y*`790T3um-*L;FE3LB>$|3J2(KGO=vPaVGwvfu&6s$#Mt"
    b"gZ=i!bpy*KiPeztAJgMAi8wZTK@M&+`S5rFaCRFOF^nKFy&7ixUt-MGwbU34TA<`gXDzAofBxtHLVqGfN~Va(@Q^{XO@Rv75m%88"
    b"S&mQUo&;Zj&oyptdfiX4=_0xMTQzU)=|k_ncG-7@{(w%<T^IyQC%{@yyWIgfCZ(L}aa4@u_SFTK3OE-yQ7fb0eZ05&l2$o5DwQ8E"
    b"zaLhP531_rcm7V^LlC6_G@pWbwOu&nnSq8~kg$1$rLq%Fm#9!%)0frZ2{!8C;1O>~{`<e&?Cjvi%D2La2Gfw)@66(ND09H?pZ7q3"
    b"++v|iQxnC=7i3n;_1u5~ooPX<sj4aon~@2lH8o^yVr+iu?fou1Ip?m#XVL`C{5SxAjv<5RaCwF0ssOlZlJ~Q%L3WQEmvUr=@x-TM"
    b"&%1ps+jTufGQ%p4xJ5BQL;4@QAc<d?<TdiI`l}Ie1Xe3$E3?9U&ED!xy;ta`cCRd-jCDz8kM;YVGATzEhnK%}BkD!Ye%Ng0oWDrR"
    b"MlzP-VIoA+r@dC=-Axw@s^??+W!^hJIBEDuWfxX5fY;+l7O8qotPLAc#5g83wm`|)=86)0eHWh}I>XYT(djndwa)%jP=r+@apfDb"
    b"u~N>8si;RsBdG3VZsg^@MVWCnc-QIQa{66oGsk6BMdbUt{nANBg0JW-11}t;f3!e2=zIEKIMHB!LTL#ml%$lC_%l$mm19(hV{CIQ"
    b"3RPqPJZ7Rf@lQX$n9=XC=qqx4`lmo>lv*Y$E+aBUANawkp&7bv;2j<YPf-(DC@~-0N(;5tNt?tYGB*rPaI@}&*-V%?Wb%uB%CU*R"
    b"np6^5C@ASs76z%)Jj;z~*@mj%@CtBJC@0S%y_kWgms|ICQ0kHgNXRMk!V0rX_=Ih8b?1yS_mM^{IHXdM;&c<|DFisJ>Yw5ysU+(L"
    b"ArZvHmp`RK&lljiSju8seV*)pDV2LD*7n5%MN-0d+y@dK(E{=_4H#sC|I?GdXP4HI<%2J-@1}t`FeVNlbNO6+VfCCbEr{VVjIN4b"
    b"j&W(2JL$f#N{)}ogbe%>l94+evj8gSzoM+xY+PQ^t1jK$2P8-DSyJ)wJkQQEj%SBpqa9$l<$P4&V_?;{zFbT!Ge4R=eW>$ByF=^4"
    b"LX3VWdoXc|i{YiF{gi9<p**ptQ&+H5W0Z~}&78TrtZTZkz{zOI9ruuVJ{KyQpuWRPmOakT1pAsE(G!jRUcujK+(@tL$uaAOA%BAQ"
    b"fyWT#G%!G3cMI~{cDoG|gD#4sl@&>^DpcjwPada8-!W6UwX}qca?;-=bu;Gwin*ivV^`E#WGGshUcJv6iyH-*LnAaUhB;D&`b+4d"
    b"9spmwoXtp&8$p&p9atS<x#Ec_Vd^$!0)6J<8j%t^A7U9b>wZSf_(1I1F+CA#VEN){h=ZK?{1m6LXgkPa8FOwB!aN@U)5yxjdL-_0"
    b"xn97j%0MN;WE>&07$jaxV^m?Je~1bs?!6=o$B9i9$uH+`EFTmyp9&L3IEN4n=AM1R<0=}|0U*os)L}-Gk;7nxRr;)zzq~LeP=J%4"
    b"L3f2VY^q7kJdiNQMHDJ2@S51>C`v+G!BzRUK+8`F{Bm$z(h{T>LX9mv4`{4~05fOKsE=hwD#V!ewoP|;0(6!Sl#^)OYu=(eGzZ{+"
    b"9;M$AR&9@xi)Ay8tTMWo$SOzn2Ez-yC|yieGjw^A-<Z+_WU~5S{UCPD4`To8Tm0+Iq4_q^Mvt`7v5g!Zc`t2f*6oX9{q^m2H!|>K"
    b"wOV*5hleIs8G5vrhb|kPHB0a%T8^Kisem6O;rT8l5?=_<*J9!M45EG8Lf0M^BrSyrp+vw%YWgl6po;Z!nxGgS)no*jgRqf&aB!HH"
    b"H|!4*&R}UG9|zgxw%3tN3kQplOph+^Ly?z~S+0V9jEd|LOL4>3CJF}Vj~8BCi>sbR0)1cm*qMbsgLf)BU5IS28trT8s&#!U;4|us"
    b"HuIg(g0Tb-G_0=__MG`w)UV-JesQct=D_dymNqWbHl~X)JL<GJHO=_VDV=DusK>VOJ?_4i_ymr5);e$8b_PbXdwt%%5P<*Aex^%F"
    b"cGt?im8RsD69cSRj}bK|40u~a9H1AG3o1~0{`tE?A;t*-U?C>I8Ok@+-{vJ<m2|!Q+gz_yeiI3hcOhYkb`k!T-UnnCc=R(o`neSE"
    b"pO_f4Z~#I_d>SMI1^tU6iTanj@OA@lrJI{8HsEkQ9uu$xkVKC?WCK%cJxvg2dMs&Cd>@Yu7X-h8{DuTdb)%|Bs;VBB*zX|!X<Df$"
    b"3V6KkDK|J5^aN=AvZWE@*;V(f)iJu)ozF}r!|t0qol&SRZeO}sF+q@<%y5>HH*+6tcCbYjABT$rboO9QLF0b-bK%0lf|;%JL80vi"
    b"3g3>%>^@X%hYWPQJZ#LimjDfPK%sKzj7Ij{hl{ZII9$-;Cjw+hDa{BVrx9BOF?BSJkXBnj(gaFS%8Hs`-(eW&3wZZA2ow^T5CO2s"
    b"9f@BKt&=F$qLe+dr=duHd)>ae>9nr!Ht$RpAVcBzG&BdFgnQ6kucQeuBU0rsw0G)*3%?`4X^y$N;Ijsz+<dSjQ6RpEw|aEQr3I1o"
    b"Fm;Ep-+_mMEVz0U(}0Ob?FulA%n<aarMY~@L-!eT+QdI6OeIX!zzXLAFOMLvE=Grkk3*c55oem>E=L8qA*#~RHk#k&G^<U?LfluV"
    b");FA_!>P@9I1A6RGy0UFk4Akcw9aD^8$|=E35*NjZYMfVw%#~p8)F#1-cR<X9CX1{i}iYi_Y7VT{lW`X*tBS@qoCxp+kcU*16QZh"
    b"Mj57_9{xx$JpP&1Gld`Uum2@_wD}zb;z7GK-V8TD&_%lkEUeeP+Q$^K!OTe(PNA3tJ>m5a9L69Sz-w&xLZSjjU?C&enC5V3S))-_"
    b"s}Ycuy3vw{!jN4-;ivCP_ka-^O4CQ9Y`n6sBKnY?dV`KcpW4T5BvA?@Y>C2*^xa;%8J}cE-g;e+0XG5@AIx}ab845BEZ8N$%X~$R"
    b"MU2s=gEg^CO&uYXk~w@+0+LPHDA90?+eHfd%owj^>mi8oM#u=ma?3?v`0*Rstnm<M;p}4K9-Enj;i+W0^nk`!E_%K)5c$9iA(a54"
    b"qgw_p6Z32=16rn{=hK%_tEQIe*xHnmC$hM#a<HsWMg}_LUq+@*ABUw3*UUHs0)j+3+XNmq&YGYDIg5idGt%$?*TbA2C`~udW|}eI"
    b"8qK$+X03<qzEL&feTA)8Od_7LUTjtTJAMY&36OW@SRnDb(R?SW+@N<fU5r6#>rE-Zhz|=;o2H;kVR-ekM}2+V<{>b-Wl(~kydx`@"
    b"@%Iw}2c6rtv?(db!ZE|%8T_Rw8&#=RUQ7K`{6j5lO5tKLcM0AFV23wvfc^ZdP<r#`sQ53y?U7QbR^GhPRd}fJhbgJH@g22+j#>p9"
    b">7~#&z}m4kn-!NOhrzu-T&R31(sq2p?MU-a9v2pgm8D`RK-TM`B%N#@jUi{+Xq6p{R_xj<)D5|G$;uZYYvc{^_yMI8?Mt9IGw}-V"
    b"RMIh+gJLSJ8RL#3k~JU6C50Z0)YnqyqqHe!qghKqGj@z3F?gMZaKDYthbr^7>VFRJR!;2QA14mfjM%wQ;H>;#XsCeI7`-Ow@@K97"
    b"o&UM}VmfIcDn0a-W_*9VbZ5lnkvfu;;Uiv@wL!0afd5R}Ggi*bnLnfm+t;n`MXPHJx`Rf?IO`7jIO$TYOoSYH*=b+5=&fEY$4AjB"
    b"N2Rj##_!N*^^ME^=j*0%`71odx0QI8%JD(vINIey*aaQm#4Y3N@#r4M)`FAVz*M9|YOG3^-(@Aa<iuXVizZ;6RDUy~y#n*Br{-`I"
    b"71&*gG^y(1_+bN3m_W3&>w!XBQ<EnOZ<IxLO7K2alNAY4xQS={N;|2*X#CDBueqOL1ITzh=7P?6oYiBCB9WX&wG7iB?dWaFzDqPe"
    b"uKLZTEzQxR5k%31NiOM>@U|?<SxoaEI&;(_ksG4`yfnXg@P1Bw8gm!;`%fgMbV}o5Sh|_>4-wRse1qwfl^%3V0XwPi#1Semz|O2M"
    b"2gBP?7Q=7`LC~6ZnbF^*0mzWZF)`3(;!a0cR+>ackee}^G6+~MQ?!|g#kJ>BLd@KCnkhnmhI6I}+bzh6s358RUa-4j%EawLLfrG("
    b"Odb!CKq|**Iv~dgp(kiLo#auC;|X8>|08uCSoR`-hWfOolR{m?f8h}02W7Q%9v<vvMxe+)e^(MA4*VOuBa<7)4?xvZlH-xA^~h5Y"
    b"Z}4I54{eGhh5m5@?L@0S{0Kz<{jd~y`~^`ti^=vds=%jM$ycRl2w3HlV}FZmfq=FJ(x(^f8X+)r{bxxZ&Z~N+(F^~9<WNsD%0b6W"
    b"=%VQj`f(#1v}D&>@aQjf_$%HVB@3f@+2|R)?$w=dB>lN|68^eZyZ=j_-QLth_SEnzO0wYI+NOpExzLI@LQdVgIPJ?y8tg^0{1nI>"
    b"GhG^}T}{meW&ki2tGMgO-=r?kj)R_BSbh+1(@baXNkT8F$1H>UpQM|C(djnMB)_boB8>BG;#d>1UQm+jCCe}{GZ(n&VCfk1g%)#a"
    b"VsC6~y+RY1KNk7Xhv(0*P98y+jci7nuE4zpOwX>C4~EsUpQy~fUan>x?O9bD?>C2*)&AbTn%urKug{w1`@z-bbkzB^wixvvd$Whz"
    b"$Ln9tKlMLeHoV7=)vKd!`QoDO?!Et|+?aoEe{S}t)r(X8w0%~3>NorI*4f}w>9I5}9X)-1+8h6RYmRD%%}ROj{%dpA_`WxpO<JGb"
    b"$>^xj@jg%V=4oS~S{J3s>8!W@c=6B~Tg~Uy*XpKn;mlXfC;h{-d$Fj^%)#pTyt6+3^iHpSR&OU?UHhB<VSIQ#>UA3D?`yZChwE?p"
    b"?C_)Qtyf2?{-9pC+J$?3?p~jMy{<eRPipRE<Hk9^>3ms_KVR-$ep_1|Z8@uzZ_cKd?#1P0`KjCd^67H2=e(O-)%5q>qt4M`&nbT^"
    b"Iqz>PH&^Sq{p;wldSqL-53@n#7pK}?Hc!ju)9w6h{?XMwc<smW)fer%cD=diT+go`zgmaWU#}*k#rkZcsipql#;SHSdsY5rvbp_u"
    b"S^B#7y*%t4zaM^|b)Rl3+L8M4p*AZaT~5l^r?abZbI-bZ{5&q1&e^K-eD&#b<M8SI&9B;Uay%H9zGxNwW6A56wc~fguZ_{=rfW4X"
    b"uRd407oS!GXVQ8cHZ|w6bzZG~aelFf6<vL9oprlSr`k3@^e#Q?sPScQ@HA;V-&*Hq=i|lRFXPgK*86q!{=2vLb)a4LK1@5GRv+f-"
    b"jW)PmShLdT)97~ib!1PM^YNFnM$7(scK)IE?NqD&`s?xKub=1oVdKNdJiHyR7xv@D_p|lI;_3SRsH|U&hKH;1VgJzTkKT`lqfYI#"
    b"H25$beuL9TWKuh_KlJyiTVi(F<b44130ppubes0|cxpaymofIr96I!noq=#xhld}#_^UH@UQaom;+KdqeJl6kP(0=6jN{foO;hzU"
    b"SwACsMiV&`FK)r>iTZ4XGaXvf)otgnKj`*avXaNkiUG%CDU|VOHRz@u)nFTV^vmqJs;Z)$^oXvPZd$!|_pFoAj_jpEyUUDrcwJSd"
    b"cKt!4H&B3w+xy<cUB#gn+EG>iQb`xav=I30$SNG=7-6?|&a+qtowbbB#4c;I2M}@In1X0w`WGOS)|%(eJd`+^;5XAkU&yIFdaz|B"
    b"3!P#u18RatmNQ?wYiKw(7YNvFl)p~Fbt&=Gimow<&MKj^*}Wb}dkm`?psuDsil&V_aZX8j=r)l(^Fbj#;}H%~Yzp(ywj)G~lS5jY"
    b"au(7Uwn8XNG$R%}z~Sv<D+Lvz+njEJ1_hvjuIvK-#aAxD6$XMIuMS86lA41azfc=xbPVn`*sTPJ7O=FHJ$;rMr~MY7(HxCX%8=Ae"
    b"b(lUzc>lq-^4`Z@(30`Zdg3M|4szCx-H(LX?$|@UsKkoE1$auo=RyC4dc7dy1&MKcO$@u!Iy3s6#s^@VxReYs4pvjvinN&S&0gET"
    b"qDiF?|7J&v(n$0ohgBvDV2Sfmq&Yf^Nn>=(po^R&83;7;Wo14XYuxV4MD<eUt>dyt&c4j>IS|`8a`HZ8c;KyPGjsV|0G%?N&T2!4"
    b";-!-?{D`}V&O7PtTS=?Ztw_RL9BG`wCmDnMWze{gZh@;vgHJ>zHr9WUdY@z^4j=(`X!;#5sa%AhNAXmKFTXO@14fSY&aeoL)-x3F"
    b"tw+>Ec&v>8<}GDC_(uwfufUEt8jq1l<-sg$tfk&y3+>9R9fb}cDyXV%K}Wwc_;;9MdyhL^)gzSPIS-&CQ5OBA*b_)k!LqUHj^NMl"
    b"HyAG-Ok=s48rHKlwGGp<*2spkM>IzO!a2InvO7*9!t3t9$Z%2;ZwrFiNarmB_|@RH&o0;&OOT`H7|SLrIYc9n)_RW7m{h6=q`$><"
    b"YK%<>Rx!m(_#KFgxqXG3u*T#FO&2cS5^i7Q03W))Q(Qzii_i;xHy`-hxxHDCS1#j4H=PdgqXcoXn{@&8U$NZK*og&TkUJO-vb1NU"
    b"F(X9w8AR9>Qg<M|zio8d=WW1|k_$pHH30HQ&t9z;#&Dg(|6XSujRG07IGNbkoI4kW3ja;PZNsByPtsT>KR*k+{hK#h@n4v2j~6!t"
    b"Av~Scruq!{vr3$l(OI%Vh6=jiz_I8qc9>watXJAZDt^L(1&eb;M)KmR(c2-L6d9K?=ET2Qt;N5o=YJE|B1*Xv@2FHMh0YEWpe}C$"
    b"G#n+4IN_wxbs<Ip@I8xpYlO`s;Ma<;BYy+HYD%hq^p6eyvawj}*nqr`fEx0*(Guojkjy8}!n>0Pmwkk&e1G8kZ6z+t(p*}~DxQT*"
    b"T9SZ$n@dkRz3qP%m;xV}gdq}sDEEcEJfsgD;+P8c2Z=cot)j@hs#dj<0o;1zE{&l%XUcb~(`F|AsZxUdpfLVNY19hnL1&porJy59"
    b"OYzj93D}pd7$M+*QQT$pOKFvgF*duOcAtT|QOB`IadO&akZO{|bv>Od0|IIf5G_DIh!K%`erVR}%f6<*aCzHd5^F(+wTPT8N3<BD"
    b")@$`!1L^kq-F5fl^~(d*+VdwmA0@VCOcwmOkA9cFs2RD;<BdkHwVv^AXVM{ck{r)vF8uIdJ*OB;e+*BE&&l6l!cJURGp$zD4QE7p"
    b"%gCc$_Ppa3Oak3Z(nVz}rp$CoiL<_1^(7yE@g9ng5Z^#QFv5?nydW-}d^OZc#1%Wfmu{L@h{o8~W#q))Nu#BMx(?COf^t^)8SCM}"
    b"S^q}z-0_P1{R5UQD;e}5p5spo&_48#;X}`n`z>3N{;>nSl7Hf=o6;yrdPmz3P)Tx@(rA09UFh}bC0~8<C;x-YZ1CX*5svlJ9E=J_"
    b"igGxEi|{eOA=my<cnIYMX^$L$_k&Sbd^jIQ*@3DA8pL`5-oi0>4q*c&W&^+%bqLELJsbq@Een*<HJ+t5A(69I*^Rh}tXX7J``9Cs"
    b"k<`CwV^tx_66ub|j^&tBe8|ZlL&Ue4ArzfHn`cI|Z(K`L_nRX1`uH>K^GqF7GJKH~mp2^B>gccCmnP1`M8TmYKRs@A$iV3II{eeg"
    b"utABFg`qh%;#0Kf{n;5-<MgoTCI<P;Q-fl}>84Dp8=cm>RI`^*t>{j@7o#1~>b0eV7VXeY(W_YppYq6v>^pi4<5iaG^>Xeq%RZj5"
    b"RB$#r{*t-SlyC8Ps=<+3()Xv%BPA&!FREt$5U{jIbjkdL7*bZ>T<#N>y|0AL$FA<ggii(?H3nA&qSx{b>A{|_(KUlP=D7<Be1Oij"
    b"IrF`zSCgf?ewg^2WB;ub7-WT^=z`+#WABhO7ii?GDS^`mV;WLn?n*b$tBE_`_nZ-C`{vQ`#e)b30FLVvmLp~9Db8$`UUr~RfLF`{"
    b"SL6=UOOJa)FGqpPbYxubTftje3f}Q6u<?NbWsO~6uiw6{Fw-G^0!N1K{9`ys%=wyk`g=($^6%^6_eH$a?=Tos1$rAEDYRIPVvd09"
    b"?h&9HO{ycCRwW+e5z)0)o26ncnVy9wu~I9d-*}~_z%1~$V^z_r*?ITyW2~XZ8Wu?F=FckhEM5aZm^|hQxT8sfZl}OxiV6Z&hZR`M"
    b"qTqJ^N1Stv<x|w@{MD!}ze4vIaVkaS=g6O;*#onc1x~<;jwu(^(QJ8%3+hOfc|0-ezROiy>yHmj@il?We^&qi7w?$~L5aRg?U`vq"
    b"2ufY&Uf%Rt7skh4dq5X9x<wY2h+n+0`#s#ee6N!w7yd+PA>7gci7i|vV%252XK)!jZI}Vlg%KD$cd+bwqM1BRLiHjB)G)X6oje)M"
    b"9K)VrsCE36GheJ%1{%M^_wm88nQqDVcQVaC8Vls%b6;^5V|>Hlc`~Cnt{a{1h0*O9H<zE2XBK<|SUdZMxdhC?_zd6jeX5!f;(7$~"
    b"nq_-;D3jhFU@`_ESuW|N+##iP)P;^5y#ir0Vbv^P%9G5c9cSjALKbLERbTA~2na%z(H^}8`O&0rc&kI&b79Q$=<b|}D^t);GYa9z"
    b"qNJ^4$lTFmAyxiv`SyPDTEV;aF^eW=*@VReBye<77|F=B85Ed&0Jz^#F5W7OB}8KqP(DQjL>o>IyIzP$R!Tx%QLvC&A?r>!lGjYY"
    b"+SHs4N9IYI^sNJwWt44}wq;`qK-`2p5-+(W{^<1Tb+%4X=7MkcJ|)8Hfhec8H2BnGQa1`D_IM0Sl9e2U#n9@3K2EpNhT|DNA-vS@"
    b"Ku=z-Yz1y9P;D4+Swv$lXv3IJZ*+i@ClAqpF9xp?v7QW!w{t&~w0}mjD$Rz0)q_0(M>hy36LU`fq*EKciWw+VffV!H7&%K`(Gl9%"
    b"b3mcBv%w<mTHuH88(uP4%HB%c0dNz&lJbfI(eiOFnido}08)^4Ds=<Bd=8OalL3VoocNMQj<rhrq+sOSy1oz_Ak6Q!%DgWo7L$L4"
    b"!;QUqlL7<TRf-hOfv1S#>-8gtLvG<Qmy=ZbjnVkhUf3vXaF4TvHDj{V@(-AK(@B%1ya06zRkD-N%Hf+4aist+(EGox?YWfzRr>wZ"
    b"pK3aeFs0nDr3f)Be+P{mN&6JFv<Az*Y~VdQ13pt%r9){<Ug^vtgo>*V3x>~3T*YweXK~}Ixo1#9#ngi!`*depDgR`9@wr=4VJ~?O"
    b"2)HYAZlh-%(s=I-G<EsqqnS9G?|HQZP&w$8#oW|VQd8wFCFP91oqOvACFvc}G&wl&Cx#3%&6B{&(31;xF@(hN$ZwBeKX(n>xCYy}"
    b"FZK>(PJYAM%Yk={zzZ{pA<6m^OJi*bI%hI_BEi|Nxf&RV&-fQPe1pkY<{U@Bec&#+^-(ezqmz{!0E)IJ@+ZQ8P0U&6(H#Z(AVovf"
    b"el!w2VGd}cHp_giqWP@24|+-(t2>z@^ZYrYf_2($^v;Z%UiZA+X|XKlLRM6v;rU0uRm!j!Bo06#n*nn>Z_55)Hev*Lib170x5aou"
    b"2NJO;DK@Eqnm>@QSaGO=I-5fb%Sf7bEtaO;Z$Y(I7xoekS(a2*v<k4iU^w{|YHP6f5O{|{R$-Rf8>_vNoe<~C0_lTfReYjKHfad-"
    b"GqE?u*x6vk)=0KOd*&{mc_b4F$a`BzA?Qj9MEx#Q>#33eCWs7!^i%~6L+m3(ICi31A0{@aQ;);LXuUHy>G2(#R-vq5%eQZ9^z-j}"
    b"rJ|_C;vO6Jjs`fP|L>LW?@mtQ<vM7he&T2OMBZbg9{@-S#l3?3O4T>=tHQpwo)y@uB7Q^kiK5a?1^Kr*&)2}>==R{jiOL~!eva7y"
    b"4=9VbU684wfxvozhdN^{PDbLKUjT|C%|3QvkF+mapGvx{a9R%uot~IOr!G6wMM<|a6QR?N=I2Mf_rd5ju8h-0zok%)M&k+iiMym1"
    b"cq?XnXf+4jUe;hsb7o+zcz>XN``4Bdx*f9JR+syquLqZ{K|4Fo`*7_{*&*VraIk*&w%2SK&F<Azd!VdbcWO;cXI}rO%&8L)<mVKZ"
    b"f6p3~)wS}d4rx7TFI|I>VG8NoSo!6wK^XlQEQ@m;$bJI*6=T-e6Q696PDaiH<v35ceUW#Yk6VTH5MuZMb-3{u25?`7AQX3D+9>tN"
    b"juouzNM9p`0*?H2y!aj58u+n7WUvI6=Kbq+_LW$|YSRy2bXLzmF-y^F692vMe0jmVtb>I`Dub%l#6)b&%AA=wk=c}4Fd`nIg4HzS"
    b"?&8=9=Va#Hn<%}J%G3R3d5oRnK5@|!>}UyCj$_UbeX)+9?+1-U$y8z+l<oH{qTvi3IqjqU%x-6q+ujv|LsB8m(FV>@RM=Bs9`Ka7"
    b"hn#t7QIJLcfrWsfx5zp05J0DGHD?H)YXog+6p;nMM7Z5DZz^#{1HD?G2E9fTouzTe$kv6os{C`cTolUG&^0%#$EP<e(OVBdR!_V9"
    b"j&4FDWB=hlztJ5Gc+bX)yx(<~;6E2Y1G-9`0`DSk(nR0w`%1yIb+OtJVr(BuHT;{x-Vlxp{*<cQh!*lNCmzzZ|2^)B<w^1$LRSQN"
    b"G06wRWaZi1FAMNU^FxzrywH+Cqg_lf1ZgOrsAXBf9~D{AisVI%naIoc=@f?V_prHmax2L(@f{l%e=XzKF_K9^5zes=|DB}rW_S@p"
    b"6+$!OOX5S=2P~^wv7TXp3E(!sJ6hdy1#?w9Q~Zlk9MT;;W+mkNmkfhRsK-lNd~vKap^yndm_tj0<qxpvAPDCdKp|JH-fyZ*UZ+F3"
    b"byIG(v<iDrf(LvkdXR)XUV;v(TeGiKa~fF+$$bYX?IO@*HTh4&OuKRs(D>VCJeGgvaf_+U3CFY*KUkmL#+v-^5<Iw%P-1;3|I%*4"
    b"^!8Yba=JuZi&Eywd{F!%1(c_kAb3KgR!{W5gaNRJSd62%=a;~U&}n+-nxdzQBFU*<$_irHT3T9__D%60ET~3|*>X_b=Y=uo#Gw-|"
    b"zDMgxnh9Zm9il=BMf*eRLe#6DGb8GNX`G_?i#KCp3DeF=x#L79*6d)%aik4WSVH+Dz94o%b;)2Z1@iq#=9@k74IOXy@D=(qeY!%C"
    b"5tvO_VkDHa=&&XkmU8@BsrRE>#j<#{kvy>kXj&R{K41w6MdCm_WPp;m=EwroHZU889m$&_M3oHkh!GG_7_WrF<b{-kZ6P5JWlb-Y"
    b"E7hagvFsBhN@&Mw)s9UXCcLjz58J0#`~9;{Q(CNtQ^&*9n#36cu_<j1u_>}b7&i0nNl<sJAV`GHi?4}zP^P*6hu|oXc19=YpYaje"
    b"1!$z={5)=Y4_EB-k&tf(H*3RZDp|k^#Uz##Tka4e=9oEPjH2xFMH@PH+)`-|g&&>39r-D%>Gvr-2RM|b2$g^K81!l<_djrehH%7^"
    b"MF^n;#Ng|5%Vbp(@Uj{t?eON!rJ6q90eVRPq33uih+-i8wshwY?1mjLH4SbOU0OSUQV=G>lhQvnbsZ1D=nx#tsSu5GacUQ`@)yw~"
    b"k%}VwyM7%Sh7*8w=6KTxki|SN6foz*Pr}-$EFBC1B_zpAn8jc_S}%aVVBx&g^yx*U=`1nhGFm5qEs>aDgnR5xE1zh!dqti)tJTyN"
    b"fV^<Mx>nl@yQhI48r_prp=u}t&_j5(r=Q&a5R`*eqKJ@yZ}@g*uS}k;S|rd2kRmtZRPBXn^FGf*MZ}9bAz}(dPg11<x;kPUhF4T1"
    b"?GRvNFU_e`0pUnhEAXrqJTs+&iISA)F(}v^_$T=U=FSjE!?0inIama!5EI=rwN@FMAnGOKy#h-_nzUEJ|CuNw@@C9hmww)Qmb+jl"
    b"|K;bK?%=Z3Z}$y!4r+EW$ac^&dZ*{2=S`m`FR{t<iGW5;F(v^RfOSydie-9eWzB|oCR(NrXuKjm(g<f4cv6BiMFrJiW4P<pV!f)P"
    b"TcON;m*_iDCBp9?ERJ88qL~?3o=wTGpl^I#G*qNG1XgpQgZ066S!l#;y-K8m{F`*{Y-~*NJ%-~56nB0uvywq*c?J1p`iw5Il(zwn"
    b"GH10veBOs2A)!&?FK+c^24uZb0?9Z|RHce0i}LRSmWia!KkEq*66fw$A>zwnJqqjxz!fdZx>~H)*^}^g${Yz|0ee||4Nvc&$DX!>"
    b"Fp&Lmwn{qFf(a;87cEsVX!5$~EF_B7O69=lngG<jsg0nNeB6NcmxH-<1mkTL=H>BVy;el}|1rFT1rrxQ7S84`@}7?);IJ#uU*#AM"
    b"(ZcMG>tkmgK#L}}4%8%ql$K1&LLE_2AZ8JW?)CZ+&xc2^Sz<Zza-t-K30mQ#l%%CJ+@?)4*si!?`CJwG+LgRDU6r$4FohE`T8@f="
    b"o@2wuGUAsZLn4B(J?=FjaUEb8L30#;qW9mz`pPmb15=3Z+8!qDW*(}{F+N((7?lfCnz-I-AK1qOZE!!$pobY1Fl;Z}zkjYra!_kX"
    b")zzcYkwU@VwIltgmMpLnI3j0P8p<>h>q4y|t->6K6FHyr^J^vZMC9K63GnWG<k_+VSBfVriUulL^Sv(h&e~_P62V^_ulUTEnser>"
    b"@gsRcR1LEz71P%pYo_he?3gvnZDT5WdK)2c1FjEUcm2E%F&+PXijJSi{os$Wm^^zRNKN?|@yiYF*5b_PK;t3oL&F+E*b6)x{n7aS"
    b"?dloRH99knswhh02ovP(z*}!8Pi<7m(7s1H8H1v#u%BiA(_%k0{#>(m(6?~NI{xp3BM5&7dQjwaU&nNp4365G%F~DWz1KppTz2m;"
    b"xew7I-ag1UB2{tOxwrrE%<kKW#GkH66G#j}0CKb63+=F<+BXUj2#@74r{6FYGY0NSEO3w0LpsLebb;bNxy0_6?`NBu<a<WchX*+R"
    b"0WB_|`)tdc-!F}c;q3vX@yO{EuX&r<CrLEOTYRHIX6s{oYh|_0rx3qyCWUaDiy-wyVZ`4vOHi~%tc&is>8MJZ6gAJp43i`H*YeCp"
    b"F|rm$9oe3>bcQw(cp70d{hpik_I)QzAZjT93_BP@Gn7zVHA%9Zp1C!e&6gJo$NV}zMYH0eQe85a5A^#%WBEYg|2M22E1Nfcu->@2"
    b"F+Q|<{dV`dDD*x67G;>cTS4C6M-PB~av4x~b<Dbqb=5&_Uaqk&;KZIT>M{rj<dCr1$BeeDf;pe5oI5_5a-R2R$B+3RARInpt{Cf4"
    b"qH|m?OYfXh9Cw9>J3I90ljJfSoG2H!?ffasmQQv`-?x@%VZi?RGof}2t9&|F$M0g(SQ8s_3DoeAeL?DB)?a)60I<oQ5v6|PFhTRh"
    b"lew(R=)x6Dg4L(@z13|W80_mz9z(LCfuvvh-D{~}Ep2jmn%m#V)LG1*1J!-pe^@*D(C{WWk55nIAp)8<z!rqB=lcj~P1j+N)$_ux"
    b"-<Ye3u+Y=?HAWr%lH>a#1z;e_lkz4nn1~Tbd)k3c6>vFFn6iR|VRBiL&l9kO6&d+-na&Oq_PLBRrWPmy8+_h5(LJo(CCT5sF^ZRk"
    b"_y`J5&`HIb>gOM^9e~fEgpx+T+32*Q7tPE;LM(P^0H4JF62U};Zl9ujlxUS-MTjygriK|2beNk3&ZpJub$cf=*?nV^p_ronGiWQb"
    b"*2Y<hssS71i|5V{M(f!Ev|5@uvsTPkby&I$hc=KA`El{oRf5tHADhxrrMQvkIc_BJT)Zs1lpaMW?F|DqS-e;&VGo`gPuj7;_jLhj"
    b"v|zC7D+4Xio;!U)TQoF4O^yACs$o0<zlb9Yy(QjQml)^sKlI`ca0?Zqi1B)g^7n9!Mi8X!LcHOf9I{4(9dq|stDVm$?R8=V<`ovW"
    b"A<zKiEe#CN_yEA_wQf3%&jwXk?H99m$={^b#+m|?e1b!Q*wP8lqKH=tEQ-MdCJGNmj`=VLE!nXSB14dU9BVWeqR3Pvd4n`NXYN3C"
    b"dA%C%*JPr2SjS0%p#-E_V9Qjn*%oq53<6!aBqaZqQf`~?$h=*LJ~%C-_35VD8}O|s$<kgB;`h=W$OlBsut8gAC(<kLHA)d!=A`~="
    b"^jeDJy#C6QrB_lRw!S!ok>bdUMaiX~t-Cs}bLy65=co~$)H$4(JGdEh+ohWWzc1dpfHeQo?dCJrCcm|DFlLrB*8a*}oKjT4Ez@Qc"
    b"ALF@<_Nw=x1v5f(`iDlRebzu6$;z%MFKuVK0TKTJmg|vWFTfAuwwcFr(2bKBxe6XvYP)q>SUf*F`k|DMt5rFb3_{K+de-m*@(;4r"
    b"t>@RyfZLI#QNT7(Y>KZ1g%U1F8@?ZI%w~ZR&<Z6^wwZ4X^-Ci*YQqZOCpbmF)j3C3B!l@=z{Jeyw6M9;LLUqK*hct7ku4?cdfsSv"
    b"<ZY1IbyyA|bAcu3Pl1(BZrd?wjHFWoq|>NlB0Vm|Ofy`GgW(QXkO`TWaWc^z_BWWYpB8q#z&oBLiwg+6pn15-5KkvxspM8gUov?e"
    b"8<J+kH6bcMErFCgh4YgI8AJ~?oMI5BP?!EG(*-+7Fefs8ME*UqwebjRf-dsVnahb*tg4N%aKE9eLe}fBqD{O_2te|BrNAB%x)M_W"
    b")ZzfiDFpIRq{KpU^xTSZ;$T|~mc_qZu5ADCwpw2Pm}t7eNCN{?O{IYp3y2-eK$;PKtApN*x(sZT($`>Rs#!!-%6oH+-_(v&h5iJs"
    b"ezkO;1*1jK2AdE8Mqi@QVCuSyLV^{b4${BszH2dF5ch=pDP@G8eu6z|7|2-+gUZAk2EH~7nQcR6qWJ0m0#Hi>1QY-O00;m803iT5"
    b"FzN{T1pol_5C8xk0001XVQgt+VRUJ4ZZCE*GBPh?Z*ysFUtxAJE^2dcZtYjwZX-nyec!Jb`FYps`-KN2SOiGGE+P^VLTFTdOGb=6"
    b"W@emdfqmr%_zJ#*KjBL_9VfPv7?PEE013+;dAd(mS5;S?s{ZL&(=19iuC8dzi}#wv>$9_$&C8yqsf!I?3h{!rY4N<mwwq}lGp#Bt"
    b"JH`t0I^}G<RwP|9S_Bpna~R<|Q{arzZsj@;!!*TqLvy@n15MXkC9O0S?IYtds+4WyB4(akE|O%*CJ-mb<xa+B9=o3AVXRB_l1Z@}"
    b"zo0Qy<=Z%{HZ*qAum<8MOkr}GY2HqC#U`&)w?4mKg9+HN11??-&F10_tfjuWHl8nCL-B`gH+6G2tQ)!{Y#jQ$z|yzZdrsYI3thV7"
    b"tu_}hi|yYr(#M3?Z*N{P@WI!-{pyns&l+Lmiwy>zALh7T8vFgHKQ`Jgwg2?T#m&@rx0prTY}@!I_PN?4+3vHSy&AhYPwf<G9fviX"
    b"HRtLnVfTo>Tjw@xOUYxqLt~y>#iSN{(7Z}hdo_%BZh-4)U60C&!$$QSN|#fcyYq_~UhjtyM><w%^SI4>VCv4hnfi9_R@Lzb$JA{u"
    b"H|<5;p&L@WsY{L2S}QM}KLBm}Deo}K)Q?!Qd!WlZlDM(f8ReaG4{--!nmMJUm*#=E>ZqOhWu#TLUl?^?6ae+W0U1{9#k7;j?#LRp"
    b"^JY8Wvr}^Cp`JO3J7^~)Q{Jjm@=jPQtkwL4$U6pe&!w~6n^Qs`+N{M1fhpfn(pY1ag4H*`xBJ7NhV2-0yXugb(*+4_YOb;DNEVii"
    b"F9JVKAy|sRdtWf-bTB+8mqa$nW=)KHO<8Lxm@z7buuqspxq>cpjxz%Bavl(8*ZRmqAmfk{%@q6Z@A}^|dB}<NfY_`tTEjl}L%a{>"
    b"_5hwoibvKQg>z2ld0NKlvKpzRu!W>|!K<iE@o>4O;G8TT<_7R2$W3^ajk1coEt&gBTqZJ3Cw9yVmtD$33kK?k^{xD%q)WznMnZ^~"
    b"yooki<w_RBnX<$pCvAieN<mXwTv9QW<YX*TM@Nf$p*&_VLSDnP8U(kyFbn?XI2VpZ#zHqO$rq~~FIkylIsOPQgeuY&99u}f7_N#b"
    b"OequZ>{7jZdYdd2&pK44qheX7<P_XsTndm%WRne+la)F%9d(3Ph0-z0LLdw0ZfWxEv!nRiaWQ`?7poIoY~}x4{NLtc?litnA!KU}"
    b"^!p3s5!(rGgcMIAWTd>iqvvTt2CZ=^PHugQklo{iY>f8e>4XgCkx9A`Bn6$&h(Ylbe3BU@N;-`+*PLW@9#rU~Aa9gIV#-jQB#|E_"
    b"Wc5!IGLz<A2|1wdQHji3W|ZJynNZL^5>l4D6dn%~3mKlQh};!!$Q5mZ$0CL1_Ax@vnt>iE@l4T}Y=b}|M-VVr9$hj1Ya5kyF4t;i"
    b"C?{S@5h#IH#u(GTijb2LQF?UVnFRNVn<xz{g@WhcY8IIURT~FCMFssGH(W@rWN=zCME+?)UJoy(H|zK`M!p?5Qn)@|y>8CFdG&HP"
    b"@Xs(Z*MHB*>=7=08WR^ng1&3eqOkiAMM8fB(ormk6mT(eI!bA^VL~T?@Ts+vTaz#&P&=#$sE<tL@L13)ZkZ(_MmWh7eGVojLN=sS"
    b"NLch}s;0S-23=WUA%_@>2#7ck3@&|73tCTTXqYvm5?T}#Z0V%HPlga;LgbLN<P&A*$$Di{l7feTu7xz3MgGK~MT1yb1f5ijSS2IL"
    b"tavJ*?BEKc=q)JCz;lTsx|zYg#S>*^vqHylFKGAoyuP~xW#;wvaLq$tREnz?%j*!i4dC6yxm+!;FU`%*xJ!Q2AlB;L`uE@Pj_^LP"
    b"<-P9XA^MBD=^p-dJ;0`0H^XLLHqHAd7X0zcuLt}Ya_t6NKd11oKReO}j60k+HA9=vzx?<F`l~#ne!SBL$S_d(@4xMQdy}Y(E9(1p"
    b"$^fQa;a{Q#3UyQ2ZZFo=!Fvo}YN@<;%ILpBUFYPH=-pLJG899pjPvNMKvJfj>$A7d{sd4<0Rj{Q6aWAK2mk;8Apo(Xm_5<}000~T"
    b"000vJ0000000000004ji00000Y-wX<ZgXXGFHTQXNkc_0ba-@7O928D0~7!N00;m803iT;^>=1hF8}~bi2wi>00000000000001h"
    b"0RsU50BmVvWo~n2b1zR*Q$sCBP)sc|E_8TwP)h*<6ay3h000O8001EX1FI3`Y!LteZ8`t|9smFU0000000000fB}y%004Alb98er"
    b"Z*y~FF)}hQV{dJ6VRB_(VsBw`WG--dP)h*<6ay3h000O8001EXtXj0NbOHbXECc`mCjbBd0000000000fB`o`004Alb98erZ*y~F"
    b"F)}hQXk=_(b#!TLUua})X)jDkLq$$gMJ-K9R8UI+0u%!j000080000X0MG(7QzZoe04x&#04o3h00000000000DuATL;wJEWpi|M"
    b"FK=^mV=*!^FKA?JUv+e8Y+q<(ZD}ubZDey_V`yP+Ze?sPb9PWm0Rj{Q6aWAK2mk;8ApksX{r$KE004Fl001EX0000000000004ji"
    b"UP=G}bY*jNb1!dmb7L_wGB0UjWq4m=Z*O#8aB^>AWiDfIa8OGD0u%!j000080000X0Ie|Ek97e60OSGy03ZMW00000000000Du8i"
    b"PXGXPWpi|MFK=^mV=*!^FKJ|KWnW}vVs&R<W@%<`E^~HJO928D0~7!N00;m803iSX6QWwk3jhG*BLDyz00000000000001h0SHk5"
    b"0CZ(@baO9nb8}-cGBPi0X?A5_ZDnqCE^v8JO928D0~7!N00;m803iUXWzoX$0RRAD1ONaV00000000000001h0SH|H0CZ(@baO9n"
    b"b8}-cGBPi3b7Ws_Wo>VAc`kEyP)h*<6ay3h000O8001EXYZztYUlafUDog+X9{>OV0000000000fB`XI004Alb98erZ*y~FF)}hQ"
    b"Z*y~FF)}h=V{db5Z7ySQa8OGD0u%!j000080000X01RYlzaa|%0OTY903HAU00000000000Du9_a{vHzWpi|MFK=^mV=*!^FK=^m"
    b"V=*!^Ut@1`X>BfZc2G+J0u%!j000080000X06I49t$P9h0G9^<03HAU00000000000Du81e*ge<Wpi|MFK=^mV=*!^FK=^mV=*!^"
    b"Uu|V=Z*qAqXi!T50u%!j000080000X0GT4~AJhu~0L>o&03HAU00000000000DuAEfdBw>Wpi|MFK=^mV=*!^FL8BYY-whBUt@1`"
    b"X>BfWc~DCM0u%!j000080000X0Q`e)tfm?O0HjO+02%-Q00000000000DuAUjQ{|2Wpi|MFK=^mV=*!^FLHHmUt@1`X>BfWc~DCM"
    b"0u%!j000080000X05S!qDEJ2e0A&#X03-ka00000000000Du9{r~m+TWpi|MFK=^mV=*!^FLHHmUuj}xcwb^~Z**U9a&KZ~E^v8J"
    b"O928D0~7!N00;m803iURNd{F`1pokU3jhEc00000000000001h0SU1H0CZ(@baO9nb8}-cGBPi7V_|Z1Uu|h}WiD`eP)h*<6ay3h"
    b"000O8001EX=DUq2Zw3GWlobE~BLDyZ0000000000fB~4c004Alb98erZ*y~FF)}hQbY*jNUt@1=aA9&~Ut(`za%3)Wc~DCM0u%!j"
    b"000080000X08h;agqsEc0JswX03-ka00000000000Du8Vy#N4oWpi|MFK=^mV=*!^FLY&dbYF9HZ)0m;W@&P5cVTj6E^v8JO928D"
    b"0~7!N00;m803iTn24pwN1ONa+4gdf-00000000000001h0VTu$0CZ(@baO9uX=G(@UukZ1WoL3>bY)~;a&&AjVQh4Bd2VBJVQpV*"
    b"X>Mg=b!J~;WoTh`X>W2ab9PWm0Rj{Q6aWAK2mk;8Apj}!nEXEq005*H001fg0000000000004jiM#%sGbY*jNb1!yjWMyw(X>N37"
    b"XL4b5Wn^D+bZjqjb#7mCbZ=v8F)}hPaCuNm0Rj{Q6aWAK2mk;8ApmDw{D{~A004*s001EX0000000000004ji&C>t?bY*jNb1!yj"
    b"WMyw(a&&AjY;bK~ZFOvPUu|z>Wo#~Uc2G+J0u%!j000080000X0E5#vQKCZu0JHQ10384T00000000000DuAH)c^o=Z*OdKFK%UT"
    b"Z*y~FUvg=4V|HI+Wo~0=E^v8wP)h*<6ay3h000O8001EXIWX!7`2_#~^bi059smFU0000000000fC0f70swYlY-wa+bZKvHFLp69"
    b"GB0Cqb7^f~VRkVtYIARHP)h{{000007XTLk3I_lH_8$TO000"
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
    def __init__(self, notify, roms, *, stop=None, components=None):
        self.notify = notify
        self.components = components or (lambda _: None)
        self.stop = stop
        self.total = 4 + (os.name == "nt") + bool(roms)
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
    inputs = (PAYLOAD_SHA256, UPSTREAM_COMMIT, platform.machine(), cpu, compiler, verilator)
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
    frame.columnconfigure(1, weight=1)
    rows = {}
    for component, name in COMPONENTS.items():
        if component == "msys2" and os.name != "nt":
            continue
        index = len(rows)
        color, caption = styles["checking"]
        square = tk.Frame(frame, width=13, height=13, background=color)
        square.grid(row=index, column=0, padx=(0, 7), pady=3)
        ttk.Label(frame, text=name).grid(row=index, column=1, sticky="w")
        label = ttk.Label(frame, text=caption, width=12, anchor="e")
        label.grid(row=index, column=2, padx=(6, 0), sticky="e")
        rows[component] = square, label

    def show(states):
        for component, state in states.items():
            if component in rows:
                square, label = rows[component]
                color, caption = styles[state]
                square.configure(background=color)
                label.configure(text=caption)

    return show


def gui(args):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    from live_menu import SessionPanel
    from run_cosim import run_scenario

    window = tk.Tk()
    window.title("NeoOSSC · OSSC Classic 1.22-aud")
    window.geometry("1020x680")
    bar = ttk.Frame(window, padding=(12, 12, 12, 3))
    bar.pack(fill="x")
    selected = tk.StringVar(value="Firmware officiel 1.22-aud · téléchargement à la demande")
    ttk.Label(bar, textvariable=selected).pack(side="left", fill="x", expand=True)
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
        name = filedialog.askopenfilename(parent=window, title="Choisir la ROM officielle",
                                          filetypes=[("OSSC BIN/JIC", ("*.bin", "*.jic")), ("Tous", "*")])
        if name:
            current = Path(name)
            selected.set(current.name)
            if running_test or panel.controls is not None:
                refresh_pending = True
            else:
                refresh_components()

    def make_runner():
        firmware = current
        report_components = component_reporter()

        def run(controls):
            roms = ("ossc_1.22-aud.bin",) if firmware is None else ()
            report_components(component_inventory(args, firmware, check_engine=False))
            progress = Progress(partial(controls.notify, "progress"), roms, stop=controls.stop,
                                components=report_components)
            try:
                ready = prepare(args, progress, roms=roms)
                progress.step("Démarrage du firmware", 1)
            except InterruptedError:
                return 0
            progress.update(0, "Attente du premier affichage LCD")
            image = firmware if firmware is not None else ready.assets / "ossc_1.22-aud.bin"
            output = new_report(args.cache, "sessions")
            output.mkdir()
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

        def work():
            try:
                report = benchmark(args, lambda text: test_events.put(("progress", text)), components=report_components)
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
        show_components(states)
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
                speed = result.get("realtime", {}).get("measured", 0)
                outcome = "Simulation validée" if status == 0 else "Échec fonctionnel"
                completion = "100 % · " if status == 0 else ""
                panel.set_status(f"{completion}{outcome} · Cadence {speed:.2%} du temps réel")
                messagebox.showinfo("Banc de test", f"{outcome}\nCadence mesurée {speed:.2%}\n{report}", parent=window)
        if not running_test:
            test_button.configure(state="disabled" if panel.controls is not None else "normal")
            if refresh_pending and panel.controls is None:
                refresh_pending = False
                refresh_components()
        window.after(120, check_test)

    ttk.Button(bar, text="Choisir la ROM", command=select_rom).pack(side="left", padx=5)
    test_button = ttk.Button(bar, text="Banc de test", command=launch_test)
    test_button.pack(side="left", padx=5)
    if os.name == "nt":
        ttk.Button(bar, text="Rapports", command=lambda: os.startfile(str(args.cache))).pack(side="left", padx=5)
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
    parser.add_argument("--test", action="store_true", help="Exécuter le banc fonctionnel")
    parser.add_argument("--board-capture", nargs=2, type=Path, metavar=("EDGES", "MANIFEST"))
    parser.add_argument("--tmds", type=Path)
    parser.add_argument("--tvp", type=Path)
    parser.add_argument("--extract-sources", type=Path, help="Extraire le code et les licences intégrés")
    args = parser.parse_args()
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
    if args.test:
        def progress(text):
            if sys.stdout is not None:
                print(text, flush=True)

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
