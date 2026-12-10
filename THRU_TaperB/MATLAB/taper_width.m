function width=taper_width(t,shape,neck,a,b)
% Full copper width (mm). The connector land overlaps the first 0.05 mm.
    switch string(shape)
        case "linear"
            q=t;
        case "smooth"
            q=smoothstep(t);
        case "early"
            q=1-(1-t).^3;
        case "late"
            q=t.^3;
        case "neck"
            width=.52+(neck-.52)*smoothstep(t/a)+(.306-neck)*smoothstep((t-b)/(1-b));
            return
        otherwise
            error('Unknown taper profile: %s',shape)
    end
    width=.52+(.306-.52)*q;
end
function v=smoothstep(t)
    t=max(0,min(1,t));
    v=t.^2.*(3-2*t);
end
