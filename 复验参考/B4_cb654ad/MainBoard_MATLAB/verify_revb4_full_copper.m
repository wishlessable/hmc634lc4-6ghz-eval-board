function verify_revb4_full_copper
% Exact full-copper FEM verification (5-8 GHz + 6 GHz 9/81 fixture cases + all-9 broadband worst)
% directly from extracted KiCad Rev B4 copper profiles of BOTH:
%   1) Rev B4 Main Board (W=0.180/flat=0.720 pullback + W_bare=0.325 + step -> W_mask=0.306 -> U1)
%   2) Rev B Matching 42 mm THRU Board (THRU_SingleEnd_W18, 0.000001 mm copper diff)
    root = fileparts(fileparts(mfilename('fullpath')));
    mbDir = fullfile(root, 'MainBoard_MATLAB');
    thDir = fullfile(root, 'THRU_SingleEnd_W18', 'MATLAB');
    bDir  = fullfile(root, 'THRU_TaperB', 'MATLAB');
    cDir  = fullfile(root, 'THRU_TaperC', 'MATLAB');
    d2Dir = fullfile(root, 'THRU_TaperD_W18', 'MATLAB');
    lDir  = fullfile(root, 'THRU', 'MATLAB', 'launch');
    tDir  = fullfile(root, 'THRU', 'MATLAB');
    oldPath = path; guard = onCleanup(@()path(oldPath)); %#ok<NASGU>
    addpath(mbDir, thDir, bDir, cDir, lDir, tDir);

    bCache = load(fullfile(bDir, 'taper_materials_cache.mat'), 'mat');
    mainSec = bCache.mat.main;
    f = (5000:10:8000)' * 1e6;
    i6 = find(f == 6e9, 1);
    win58_62 = f >= 5.8e9 & f <= 6.2e9;

    [gb306, zb306] = propVec([mainSec.externalL, mainSec.C(1), mainSec.currentFactor, mainSec.lossTangent(1)], f);
    [gm306, zm306] = propVec([mainSec.externalL, mainSec.C(2), mainSec.currentFactor, mainSec.lossTangent(2)], f);

    % Build masked step (6.480 -> 6.700 mm) and masked U1 taper (17.8688 -> 18.6370 mm) directly from extracted KiCad CSVs
    stepProf = readtable(fullfile(mbDir, 'MainBoard_maskstep_profile.csv'));
    u1Prof   = readtable(fullfile(mbDir, 'MainBoard_u1_taper_profile.csv'));
    stepABCD = buildMaskedSectionABCD(stepProf, f, 10);
    u1ABCD   = buildMaskedSectionABCD(u1Prof, f, 14);

    % Uniform masked lines:
    %   Main Board: 6.700 -> 17.8688 mm (11.1688 mm)
    %   THRU Board: 6.700 -> 35.300 mm (28.600 mm total center masked line -> 14.300 mm half)
    mbUniformMaskABCD   = lineMat(gm306 * (17.8688 - 6.700) * 1e-3, zm306);
    thruUniformMaskABCD = lineMat(gm306 * (42.0 - 2*6.700) * 1e-3, zm306);
    oldMaskABCD         = lineMat(gm306 * (17.8688 - 6.480) * 1e-3, zm306);

    dummyBase = sparameters(abcd2s(taper_uniform(mainSec, 2.05, f), 50), f, 50);

    % Profiles
    profRevA = readtable(fullfile(mbDir, 'MainBoard_RevA_launch_profile.csv'));
    profC    = readtable(fullfile(cDir,  'THRU_TaperC_profile.csv'));
    profD2   = readtable(fullfile(d2Dir, 'THRU_TaperD_W18_profile.csv'));
    profRevB = readtable(fullfile(mbDir, 'MainBoard_launch_profile.csv'));      % 0 .. 6.480 mm (launch + bare 0.325 + bare half of step!)
    profThB  = readtable(fullfile(thDir, 'THRU_SingleEnd_W18_profile.csv'));    % 0 .. 6.480 mm

    % Pure launch slice of Rev B (0 .. 2.595 mm)
    profRevB_launch = profRevB(profRevB.x1_mm <= 2.596, :);

    fprintf('\n=== Solving Exact Full-Copper Rev B Main Board (Single Port -> U1) ===\n');
    [~, endsRevA]  = solve_launch_network(build_launch_sections(.07, .0012, profRevA), dummyBase);
    [~, endsC]     = solve_launch_network(build_launch_sections(.07, .0012, profC), dummyBase);
    [~, endsD2]    = solve_launch_network(build_launch_sections(.07, .0012, profD2), dummyBase);
    [~, endsRevBL] = solve_launch_network(build_launch_sections(.07, .0012, profRevB_launch), dummyBase);
    [~, endsRevB]  = solve_launch_network(build_launch_sections(.07, .0012, profRevB), dummyBase); % 0 .. 6.480 mm!
    [~, endsThB]   = solve_launch_network(build_launch_sections(.07, .0012, profThB), dummyBase);

    rA = evalLegacy(endsRevA, profRevA.x1_mm(end), 'RevA 原主板 (0.85 直线)');
    rC = evalLegacy(endsC,    profC.x1_mm(end),    '若照搬 C 版 (0.15/1.71)');
    rD2= evalLegacy(endsD2,   profD2.x1_mm(end),   '若照搬 D2 版 (0.18/1.33)');

    % Evaluate Rev B4 Main Board (all 9 fixture cases across FULL 5-8 GHz band!)
    rB.label = "Rev B4 主板 (0.18/0.72 + 裸铜0.325)";
    toU1_B = pagemtimes(stepABCD, pagemtimes(mbUniformMaskABCD, u1ABCD));
    feed_B = pagemtimes(stepABCD, mbUniformMaskABCD);
    rB.launch9_S11 = zeros(9,1); rB.launch9_S21 = zeros(9,1);
    rB.feed9_S11   = zeros(9,1); rB.feed9_S21   = zeros(9,1);
    rB.u1_9_S11    = zeros(9,1); rB.u1_9_S21    = zeros(9,1);
    rB.u1All9Band_S11 = zeros(numel(f), 9);
    for a = 1:9
        [rB.launch9_S11(a), rB.launch9_S21(a)] = abcd2db1(endsRevBL{a}(:,:,i6));
        [rB.feed9_S11(a),   rB.feed9_S21(a)]   = abcd2db1(endsRevB{a}(:,:,i6) * feed_B(:,:,i6));
        [rB.u1_9_S11(a),    rB.u1_9_S21(a)]    = abcd2db1(endsRevB{a}(:,:,i6) * toU1_B(:,:,i6));
        Sa = abcd2s(pagemtimes(endsRevB{a}, toU1_B), 50);
        rB.u1All9Band_S11(:, a) = 20*log10(abs(squeeze(Sa(1,1,:))));
    end
    [wAll9Band, iAll9] = max(rB.u1All9Band_S11(:));
    [iFreqW, iCaseW] = ind2sub(size(rB.u1All9Band_S11), iAll9);
    rB.launchNomS = abcd2s(endsRevBL{1}, 50);
    rB.fullU1NomS = abcd2s(pagemtimes(endsRevB{1}, toU1_B), 50);
    rB.launchBand_S11 = 20*log10(abs(squeeze(rB.launchNomS(1,1,:))));
    rB.u1Band_S11     = 20*log10(abs(squeeze(rB.fullU1NomS(1,1,:))));
    rB.u1Band_S21     = 20*log10(abs(squeeze(rB.fullU1NomS(2,1,:))));
    rB.u1All9Worst5to8 = wAll9Band;
    fprintf('  %-38s | Launch Nom/W9=%6.2f/%6.2f (%d/9) | ToU1 Nom/W9=%6.2f/%6.3f (%d/9) | S21=%.4f (W9 %.4f) | Nom 5-8G=%.2f | All9 5-8G=%.2f (@ %.2f GHz, case %d)\n', ...
        rB.label, rB.launch9_S11(1), max(rB.launch9_S11), sum(rB.launch9_S11<-20), ...
        rB.u1_9_S11(1), max(rB.u1_9_S11), sum(rB.u1_9_S11<-20), rB.u1_9_S21(1), min(rB.u1_9_S21), ...
        max(rB.u1Band_S11), wAll9Band, f(iFreqW)/1e9, iCaseW);

    % Export updated Main Board Touchstone .s2p files
    exportS2P(rB.launchNomS, f, fullfile(mbDir, 'MainBoard_W18_SinglePort_Launch.s2p'), ...
        'Rev B HMC634LC4 main board single-port LAUNCH (coax mating plane to x=2.595 mm, W=0.180/flat=0.720 full pullback)');
    exportS2P(rB.fullU1NomS, f, fullfile(mbDir, 'MainBoard_W18_SinglePort_ToU1.s2p'), ...
        'Rev B HMC634LC4 main board COMPLETE SINGLE PORT (coax mating plane to U1 RFIN/RFOUT pad edge x=18.637 mm, W_bare=0.325/W_mask=0.306)');

    % Export Main Board 9-case & summary CSVs
    taps = [0.37, 0, 0.74]; modes = ["matched", "seriesL", "shuntC"];
    tapCol = zeros(9,1); modeCol = strings(9,1);
    for a = 1:9, tapCol(a) = taps(ceil(a/3)); modeCol(a) = modes(mod(a-1,3)+1); end
    cases9Tbl = table(tapCol, modeCol, ...
        rA.launch9_S11, rC.launch9_S11, rB.launch9_S11, rB.launch9_S21, ...
        rA.feed9_S11,   rC.feed9_S11,   rB.feed9_S11,   rB.feed9_S21, ...
        rA.u1_9_S11,    rC.u1_9_S11,    rB.u1_9_S11,    rB.u1_9_S21, ...
        'VariableNames', {'Contact_mm','Reactance', ...
        'RevA_Launch_S11_dB','RevC_Launch_S11_dB','RevB_Launch_S11_dB','RevB_Launch_S21_dB', ...
        'RevA_Feed17p87_S11_dB','RevC_Feed17p87_S11_dB','RevB_Feed17p87_S11_dB','RevB_Feed17p87_S21_dB', ...
        'RevA_ToU1_S11_dB','RevC_ToU1_S11_dB','RevB_ToU1_S11_dB','RevB_ToU1_S21_dB'});
    writetable(cases9Tbl, fullfile(mbDir, 'mainboard_9cases_6GHz.csv'));

    allR = {rA, rC, rD2, rB};
    nV = numel(allR);
    vName=strings(nV,1); lNom=zeros(nV,1); lW9=zeros(nV,1); lP9=zeros(nV,1);
    fNom=zeros(nV,1); fW9=zeros(nV,1); fP9=zeros(nV,1); fS21=zeros(nV,1);
    uNom=zeros(nV,1); uW9=zeros(nV,1); uP9=zeros(nV,1); uS21=zeros(nV,1); uWS21=zeros(nV,1);
    u58=zeros(nV,1); u5_8=zeros(nV,1); uMinS21=zeros(nV,1);
    for k=1:nV
        rr=allR{k}; vName(k)=rr.label;
        lNom(k)=rr.launch9_S11(1); lW9(k)=max(rr.launch9_S11); lP9(k)=sum(rr.launch9_S11<-20);
        fNom(k)=rr.feed9_S11(1); fW9(k)=max(rr.feed9_S11); fP9(k)=sum(rr.feed9_S11<-20); fS21(k)=rr.feed9_S21(1);
        uNom(k)=rr.u1_9_S11(1); uW9(k)=max(rr.u1_9_S11); uP9(k)=sum(rr.u1_9_S11<-20);
        uS21(k)=rr.u1_9_S21(1); uWS21(k)=min(rr.u1_9_S21);
        u58(k)=max(rr.u1Band_S11(win58_62)); u5_8(k)=max(rr.u1Band_S11); uMinS21(k)=min(rr.u1Band_S21);
    end
    sumTbl = table(vName, lNom, lW9, lP9, fNom, fW9, fP9, fS21, uNom, uW9, uP9, uS21, uWS21, u58, u5_8, uMinS21, ...
        'VariableNames', {'Variant','Launch_Nom_S11','Launch_Worst9_S11','Launch_Pass9', ...
        'Feed17p87_Nom_S11','Feed17p87_Worst9_S11','Feed17p87_Pass9','Feed17p87_Nom_S21', ...
        'ToU1_Nom_S11','ToU1_Worst9_S11','ToU1_Pass9','ToU1_Nom_S21','ToU1_Worst9_S21', ...
        'ToU1_Worst_5p8to6p2','ToU1_Worst_5to8','ToU1_MinS21_5to8'});
    writeUtf8Csv(sumTbl, fullfile(mbDir, 'mainboard_single_end_summary.csv'));

    % === EXACT FULL-COPPER REV B 42 mm THRU VERIFICATION (81 CASES + 5-8 GHz) ===
    fprintf('\n=== Solving Exact Full-Copper Rev B 42 mm THRU Board ===\n');
    stepThProf = readtable(fullfile(thDir, 'THRU_SingleEnd_W18_maskstep_profile.csv'));
    stepThABCD = buildMaskedSectionABCD(stepThProf, f, 10);
    % Reverse of left half (0..6.700 mm)
    leftHalfBand = pagemtimes(endsThB{1}, stepThABCD);
    rightHalfBand = flipABCD(leftHalfBand);
    thruNomABCD = pagemtimes(leftHalfBand, pagemtimes(thruUniformMaskABCD, rightHalfBand));
    thruNomS = abcd2s(thruNomABCD, 50);
    thruBandS11 = 20*log10(abs(squeeze(thruNomS(1,1,:))));
    thruBandS21 = 20*log10(abs(squeeze(thruNomS(2,1,:))));

    % 81 fixture combinations at 6 GHz
    s11_81 = zeros(81,1); s21_81 = zeros(81,1);
    cA = zeros(81,1); mA = strings(81,1); cB = zeros(81,1); mB = strings(81,1);
    idx = 0;
    Tmid6 = thruUniformMaskABCD(:,:,i6);
    Tstep6 = stepThABCD(:,:,i6);
    for a = 1:9
        Ta = endsThB{a}(:,:,i6) * Tstep6;
        for b = 1:9
            idx = idx + 1;
            Tb = endsThB{b}(:,:,i6) * Tstep6;
            TbRev = [Tb(2,2), Tb(1,2); Tb(2,1), Tb(1,1)];
            [s11_81(idx), s21_81(idx)] = abcd2db1(Ta * Tmid6 * TbRev);
            cA(idx) = tapCol(a); mA(idx) = modeCol(a);
            cB(idx) = tapCol(b); mB(idx) = modeCol(b);
        end
    end
    fprintf('  Rev B 42 mm THRU (6 GHz): Nom S11 = %.3f dB | Worst81 = %.3f dB | Pass(< -20) = %d/81 | Nom S21 = %.4f dB (W81 %.4f)\n', ...
        s11_81(1), max(s11_81), sum(s11_81 < -20), s21_81(1), min(s21_81));
    fprintf('  Rev B 42 mm THRU (Band) : 5.8-6.2 GHz W = %.3f dB | 5-8 GHz W = %.3f dB | Min S21 = %.4f dB\n', ...
        max(thruBandS11(win58_62)), max(thruBandS11), min(thruBandS21));

    exportS2P(thruNomS, f, fullfile(thDir, 'THRU_SingleEnd_W18.s2p'), ...
        'Rev B 42 mm matching THRU board (W=0.180/flat=0.720 full pullback + W_bare=0.325 + W_mask=0.306, exact copper parity with Rev B main board)');
    thCases = table(cA, mA, cB, mB, s11_81, s21_81, ...
        'VariableNames', {'J1_Contact_mm','J1_Reactance','J2_Contact_mm','J2_Reactance','S11_dB','S21_dB'});
    writetable(thCases, fullfile(thDir, 'THRU_SingleEnd_W18_cases_6GHz.csv'));
    thBand = table(f/1e9, thruBandS11, thruBandS21, 'VariableNames', {'Frequency_GHz','S11_dB','S21_dB'});
    writetable(thBand, fullfile(thDir, 'THRU_SingleEnd_W18_5to8GHz.csv'));

    % Also update Main Board comparison plots!
    bandTbl = table(f/1e9, ...
        rA.launchBand_S11, rC.launchBand_S11, rD2.launchBand_S11, rB.launchBand_S11, ...
        rA.u1Band_S11, rC.u1Band_S11, rD2.u1Band_S11, rB.u1Band_S11, ...
        rA.u1Band_S21, rC.u1Band_S21, rD2.u1Band_S21, rB.u1Band_S21, ...
        'VariableNames', {'Frequency_GHz', ...
        'RevA_Launch_S11','RevC_Launch_S11','RevD2_Launch_S11','RevB_Launch_S11', ...
        'RevA_ToU1_S11','RevC_ToU1_S11','RevD2_ToU1_S11','RevB_ToU1_S11', ...
        'RevA_ToU1_S21','RevC_ToU1_S21','RevD2_ToU1_S21','RevB_ToU1_S21'});
    writetable(bandTbl, fullfile(mbDir, 'mainboard_5to8GHz_comparison.csv'));

    drawRevBSummaryPlot(bandTbl, rA, rC, rB, thruBandS11, thruBandS21, s11_81, mbDir);

    function r = evalLegacy(ends, edge, lbl)
        bareLen = max(0, 6.48 - edge);
        bareABCD = lineMat(gb306 * bareLen * 1e-3, zb306);
        feedABCD = pagemtimes(bareABCD, oldMaskABCD);
        toU1ABCD = pagemtimes(feedABCD, u1ABCD);
        r.label = string(lbl);
        r.launch9_S11=zeros(9,1); r.launch9_S21=zeros(9,1);
        r.feed9_S11=zeros(9,1); r.feed9_S21=zeros(9,1);
        r.u1_9_S11=zeros(9,1); r.u1_9_S21=zeros(9,1);
        for aa=1:9
            [r.launch9_S11(aa), r.launch9_S21(aa)] = abcd2db1(ends{aa}(:,:,i6));
            [r.feed9_S11(aa),   r.feed9_S21(aa)]   = abcd2db1(ends{aa}(:,:,i6)*feedABCD(:,:,i6));
            [r.u1_9_S11(aa),    r.u1_9_S21(aa)]    = abcd2db1(ends{aa}(:,:,i6)*toU1ABCD(:,:,i6));
        end
        r.launchNomS = abcd2s(ends{1}, 50);
        r.fullU1NomS = abcd2s(pagemtimes(ends{1}, toU1ABCD), 50);
        r.launchBand_S11 = 20*log10(abs(squeeze(r.launchNomS(1,1,:))));
        r.u1Band_S11     = 20*log10(abs(squeeze(r.fullU1NomS(1,1,:))));
        r.u1Band_S21     = 20*log10(abs(squeeze(r.fullU1NomS(2,1,:))));
        fprintf('  %-38s | Launch Nom/W9=%6.2f/%6.2f (%d/9) | ToU1 Nom/W9=%6.2f/%6.2f (%d/9) | S21=%.4f (W9 %.4f) | 5-8G=%.2f\n', ...
            lbl, r.launch9_S11(1), max(r.launch9_S11), sum(r.launch9_S11<-20), ...
            r.u1_9_S11(1), max(r.u1_9_S11), sum(r.u1_9_S11<-20), r.u1_9_S21(1), min(r.u1_9_S21), max(r.u1Band_S11));
    end

    function T = buildMaskedSectionABCD(prof, fVec, nS)
        g = struct('erSubstrate', 4.4, 'dfSubstrate', .020, 'erMask', 3.8, 'dfMask', .030, ...
            'copper_mm', .04064, 'etchNarrowing_mm', .01778, ...
            'maskTop_mm', .01524, 'maskSlot_mm', .03048, 'height_mm', .2104);
        edges = linspace(prof.x0_mm(1), prof.x1_mm(end), nS + 1)';
        mids = 0.5*(edges(1:end-1) + edges(2:end)); dx = diff(edges);
        xNodes = [prof.x0_mm; prof.x1_mm(end)];
        wNodes = [prof.w0_mm; prof.w1_mm(end)];
        gNodes = [prof.gap0_mm; prof.gap1_mm(end)];
        [xU, iu] = unique(xNodes);
        wM = interp1(xU, wNodes(iu), mids, 'linear');
        gM = interp1(xU, gNodes(iu), mids, 'linear');
        T = repmat(eye(2), 1, 1, numel(fVec));
        for s = 1:nS
            g.width_mm = wM(s); g.gap_mm = gM(s);
            sec = thru_cross_section(g, 0.0012, 4);
            [gm, zc] = propVec([sec.externalL, sec.C(2), sec.currentFactor, sec.lossTangent(2)], fVec);
            T = pagemtimes(T, lineMat(gm * dx(s) * 1e-3, zc));
        end
    end
end

function drawRevBSummaryPlot(bt, rA, rC, rB, thS11, thS21, s11_81, outDir)
    vis = 'on'; if batchStartupOptionUsed, vis = 'off'; end
    font = 'Microsoft YaHei';
    fig = figure('Color', 'w', 'Position', [40 40 1320 740], 'Visible', vis);
    lay = tiledlayout(fig, 2, 3, 'Padding', 'compact', 'TileSpacing', 'compact');
    title(lay, 'Rev B4 全实铜射频回归验证（W=0.180 / flat=0.720 全退地铜 + 裸铜段 0.325 mm 50 Ω 补偿）', ...
        'FontName', font, 'FontSize', 15.0, 'FontWeight', 'bold');
    subtitle(lay, '直接提取自 Rev B4 主板与配套 42 mm THRU 真实灌铜（两者铜形偏差 ≤ 0.000001 mm；无源馈线至 U1 理想 50 Ω 端接）', ...
        'FontName', font, 'FontSize', 10);

    f = bt.Frequency_GHz;
    cA=[0.76 0.40 0.16]; cC=[0.04 0.44 0.54]; cD=[0.44 0.34 0.68]; cB=[0.08 0.56 0.42];

    % (1) Complete Single Port to U1 S11 (5-8 GHz: nominal + all-9 envelope!)
    ax1 = nexttile(lay); hold(ax1, 'on');
    all9Max = max(rB.u1All9Band_S11, [], 2);
    hEnv = plot(ax1, f, all9Max, '-', 'Color', [0.85 0.35 0.25], 'LineWidth', 1.5);
    h1=plot(ax1, f, bt.RevA_ToU1_S11, '--', 'Color', cA, 'LineWidth', 1.6);
    h2=plot(ax1, f, bt.RevC_ToU1_S11, ':',  'Color', cC, 'LineWidth', 1.7);
    h3=plot(ax1, f, bt.RevD2_ToU1_S11,'-.', 'Color', cD, 'LineWidth', 1.6);
    h4=plot(ax1, f, bt.RevB_ToU1_S11, '-',  'Color', cB, 'LineWidth', 2.4);
    xline(ax1, 6, ':', 'Color', [0.5 0.5 0.5]); yline(ax1, -20, ':', 'Color', [0.5 0.5 0.5]);
    xlim(ax1,[5 8]); ylim(ax1,[-35 -14]);
    title(ax1, '主板完整单端口 S_{11}（同轴面→U1 焊盘）', 'FontName', font, 'FontSize', 11.5, 'FontWeight', 'bold');
    xlabel(ax1,'频率（GHz）','FontName',font); ylabel(ax1,'S_{11}（dB）','FontName',font);
    legend(ax1,[h1 h2 h3 h4 hEnv],{'RevA(标称)','照搬C(标称)','照搬D2(标称)','Rev B4(标称)','Rev B4 9工况包络'},'Location','southeast','FontName',font,'FontSize',8.2);
    ax1.FontName=font; ax1.Box='off'; grid(ax1,'on'); ax1.GridAlpha=0.16;

    % (2) Complete Single Port to U1 S21 (5-8 GHz) — callout cleanly at bottom-left!
    ax2 = nexttile(lay); hold(ax2, 'on');
    plot(ax2, f, bt.RevA_ToU1_S21, '--', 'Color', cA, 'LineWidth', 1.8);
    plot(ax2, f, bt.RevC_ToU1_S21, ':',  'Color', cC, 'LineWidth', 1.9);
    plot(ax2, f, bt.RevD2_ToU1_S21,'-.', 'Color', cD, 'LineWidth', 1.8);
    plot(ax2, f, bt.RevB_ToU1_S21, '-',  'Color', cB, 'LineWidth', 2.5);
    xline(ax2, 6, ':', 'Color', [0.5 0.5 0.5]);
    xlim(ax2,[5 8]); ylim(ax2,[-0.75 -0.40]);
    title(ax2, '主板单端口插损 S_{21}（同轴面→U1 焊盘）', 'FontName', font, 'FontSize', 11.5, 'FontWeight', 'bold');
    xlabel(ax2,'频率（GHz）','FontName',font); ylabel(ax2,'S_{21}（dB）','FontName',font);
    text(ax2, 5.15, -0.68, sprintf('Rev B4 @ 6 GHz:\n标称 %.3f dB\n最差 %.3f dB', rB.u1_9_S21(1), min(rB.u1_9_S21)), ...
        'FontName', font, 'FontSize', 9, 'Color', cB, 'BackgroundColor', [0.96 0.99 0.98], 'EdgeColor', [0.78 0.88 0.85], 'Margin', 4);
    ax2.FontName=font; ax2.Box='off'; grid(ax2,'on'); ax2.GridAlpha=0.16;

    % (3) Matching 42 mm Rev B THRU S11 & S21 — ylim [-40 -12] so -34.79 dB peak isn't clipped!
    ax3 = nexttile(lay); hold(ax3, 'on');
    yyaxis(ax3, 'left');
    plot(ax3, f, thS11, '-', 'Color', cB, 'LineWidth', 2.2);
    yline(ax3, -20, ':', 'Color', [0.5 0.5 0.5]);
    ylim(ax3, [-40 -12]); ylabel(ax3, 'THRU S_{11}（dB）', 'FontName', font);
    yyaxis(ax3, 'right');
    plot(ax3, f, thS21, '--', 'Color', cA, 'LineWidth', 1.8);
    ylim(ax3, [-1.7 -0.8]); ylabel(ax3, 'THRU S_{21}（dB）', 'FontName', font);
    xline(ax3, 6, ':', 'Color', [0.5 0.5 0.5]); xlim(ax3, [5 8]);
    title(ax3, sprintf('配套 42 mm THRU（6 GHz 81组: %d/81, W=%.2f dB）', sum(s11_81<-20), max(s11_81)), ...
        'FontName', font, 'FontSize', 11.2, 'FontWeight', 'bold');
    xlabel(ax3,'频率（GHz）','FontName',font);
    ax3.FontName=font; ax3.Box='off'; grid(ax3,'on'); ax3.GridAlpha=0.16;

    % (4-6) 3x3 Heatmaps: RevA ToU1, RevC ToU1, RevB1 ToU1
    cstop = [-32, -26, -22, -20.001, -20, -17.5, -15];
    rgb   = [.20 .43 .53; .42 .67 .76; .74 .87 .90; .91 .95 .95; 1 .92 .74; .94 .63 .37; .74 .30 .19];
    cmap  = interp1(cstop, rgb, linspace(cstop(1), cstop(end), 512));
    order = [4 5 6; 1 2 3; 7 8 9];
    mats = {rA.u1_9_S11(order), rC.u1_9_S11(order), rB.u1_9_S11(order)};
    lbls = {'RevA 原主板 · 至 U1 焊盘', '若照搬 C 版 · 至 U1 焊盘', 'Rev B4 主板 · 至 U1 焊盘'};
    for k = 1:3
        ax = nexttile(lay); v = mats{k};
        imagesc(ax, v, [-32 -15]); colormap(ax, cmap); axis(ax, 'image');
        title(ax, sprintf('%s\n%d/9 达标（< -20 dB）· 最差 %.2f dB', lbls{k}, nnz(v<-20), max(v(:))), ...
            'FontName', font, 'FontSize', 10.5, 'FontWeight', 'bold');
        xticks(ax,1:3); yticks(ax,1:3);
        xticklabels(ax,{'匹配','串联 L','并联 C'}); yticklabels(ax,{'0 mm','0.37 mm','0.74 mm'});
        xlabel(ax,'接头失配','FontName',font); if k==1, ylabel(ax,'压针位置','FontName',font); end
        ax.FontName=font; ax.TickLength=[0 0]; ax.Box='off'; hold(ax,'on');
        for s=1.5:2.5
            line(ax,[s s],[0.5 3.5],'Color','w','LineWidth',1.2);
            line(ax,[0.5 3.5],[s s],'Color','w','LineWidth',1.2);
        end
        for rr=1:3, for cc=1:3
            val=v(rr,cc); ink=[0.08 0.16 0.20];
            if val>=-20, ink=[0.35 0.14 0.05]; end
            if val<-27 || val>-16.5, ink=[1 1 1]; end
            text(ax,cc,rr,sprintf('%.2f',val),'HorizontalAlignment','center','FontName',font,'FontSize',10.5,'FontWeight','bold','Color',ink);
        end, end
    end
    exportgraphics(fig, fullfile(outDir, 'RevB4_FullCopper_Verification.png'), 'Resolution', 155, 'BackgroundColor', 'white');
    if batchStartupOptionUsed, close(fig); end
end

function Tr = flipABCD(T)
    Tr = T;
    Tr(1,1,:) = T(2,2,:);
    Tr(2,2,:) = T(1,1,:);
end
function exportS2P(S, fVec, sFile, desc)
    rfwrite(sparameters(S, fVec, 50), sFile, 'Format', 'RI', 'FrequencyUnit', 'GHz', 'ForceOverwrite', true);
    meta = ["! " + string(desc); "! Nominal 0.37 mm contact, matched equivalent Samtec body at 0.035*sqrt(f_GHz) dB loss."; "! Exact extracted KiCad Rev B filled copper, quasi-TEM RLGC cascade (5-8 GHz, 50-ohm ports)."];
    writelines([meta; readlines(sFile)], sFile);
end
function writeUtf8Csv(tbl, filename)
    fid = fopen(filename, 'w', 'n', 'UTF-8'); assert(fid >= 0);
    fprintf(fid, '%s\n', [char(65279), strjoin(tbl.Properties.VariableNames, ',')]);
    fclose(fid);
    writetable(tbl, filename, 'WriteMode', 'append', 'WriteVariableNames', false, 'Encoding', 'UTF-8');
end
function [gm, zc] = propVec(p, fVec)
    om = 2*pi*fVec(:); rs = sqrt(pi*fVec(:)*4*pi*1e-7/5.8e7);
    s = 1i*om*p(1) + (1+1i)*rs*p(3); y = om*p(2).*(1i+p(4));
    gm = sqrt(s.*y); zc = sqrt(s./y);
end
function T = lineMat(gl, zc)
    a=cosh(gl); b=sinh(gl); T=zeros(2,2,numel(gl));
    T(1,1,:)=a; T(2,2,:)=a; T(1,2,:)=zc.*b; T(2,1,:)=b./zc;
end
function [s11, s21] = abcd2db1(T)
    a=T(1,1); b=T(1,2)/50; c=T(2,1)*50; d=T(2,2); den=a+b+c+d;
    s11=20*log10(abs((a+b-c-d)/den)); s21=20*log10(abs(2/den));
end