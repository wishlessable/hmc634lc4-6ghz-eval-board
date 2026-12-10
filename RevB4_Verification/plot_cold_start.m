function plot_cold_start
    base = fileparts(mfilename('fullpath'));
    old = readmatrix(fullfile(base,'B3_cold12_reference.csv'));
    fresh = readmatrix(fullfile(base,'release','cold12_trace.csv'));
    fig = figure('Visible','off','Color','white','Position',[80 80 900 490]);
    ax = axes(fig); hold(ax,'on'); grid(ax,'on');
    plot(ax,(old(:,1)-.003)*1e6,old(:,2),'LineWidth',2,'Color',[.70 .22 .14]);
    plot(ax,(fresh(:,1)-.003)*1e6,fresh(:,2),'LineWidth',2,'Color',[.10 .39 .61]);
    yline(ax,5.40,'--','5.40 V 设计上限','LabelVerticalAlignment','bottom');
    xlim(ax,[-5,180]); ylim(ax,[-.6,10.5]);
    xlabel(ax,'从输入开始上升计时（µs）'); ylabel(ax,'TP1 漏极电压（V）');
    title(ax,'冷板误接 12 V 时的漏极波形');
    subtitle(ax,'ngspice · 50 µs 上升沿 · 两路 POR 均为 80 µs · 70 °C · 100 kΩ 近空载');
    legend(ax,{'B3 复验（Q3 门限 1.02 V）','B4（Q3 门限 1.00 V）'},'Location','northeast');
    set(ax,'FontName','Microsoft YaHei','FontSize',11)
    exportgraphics(fig,fullfile(base,'B3_B4_cold_start.png'),'Resolution',160);
    close(fig);
end
