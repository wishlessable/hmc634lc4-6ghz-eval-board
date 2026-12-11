"""读取二端口 Touchstone 的 S 矩阵，检查并跳过独立噪声记录。"""
import cmath
import math
from pathlib import Path

UNITS = {'HZ': 1e-9, 'KHZ': 1e-6, 'MHZ': 1e-3, 'GHZ': 1.0}


def option_line(line, *, legacy=False):
    number, text = line
    if not text.startswith('#'):
        raise ValueError(f'{number}: missing # option line')
    fields = text[1:].split()
    groups = {**dict.fromkeys(UNITS, 'unit'), **dict.fromkeys(('RI', 'MA', 'DB'), 'format'),
              'S': 'parameter', 'R': 'reference'}
    supplied = {}
    while fields:
        field = fields.pop(0)
        group = groups.get(field)
        if group is None or group in supplied:
            raise ValueError(f'{number}: unsupported or repeated option {field}')
        supplied[group] = field
        if field == 'R':
            if not fields:
                raise ValueError(f'{number}: missing reference resistance')
            references = [fields.pop(0)]
            # Version 1.1 allows two port references only at the end of the option line.
            if legacy and len(fields) == 1 and fields[0] not in groups:
                references.append(fields.pop())
            if any(float(value) != 50. for value in references):
                raise ValueError(f'{number}: only 50 ohms on both ports is supported')
    return UNITS[supplied.get('unit', 'GHZ')], supplied.get('format', 'MA')


def v2_sections(lines):
    """验证所支持的完整单端二端口格式和必备关键词。"""
    first, *remaining = lines
    version = first[1].split(']', 1)[-1].strip()
    if not first[1].startswith('[VERSION]') or version not in ('2.0', '2.1'):
        raise ValueError('Expected [Version] 2.0 or 2.1')
    if len(remaining) < 3:
        raise ValueError('Incomplete Touchstone 2 header')
    options = option_line(remaining[0])
    ports = remaining[1][1].partition(']')
    if ports[0] != '[NUMBER OF PORTS' or ports[2].strip() != '2':
        raise ValueError('Only [Number of Ports] 2 is supported')
    header = {}
    network, noise = [], []
    state = 'header'
    for number, text in remaining[2:]:
        if state == 'end':
            raise ValueError(f'{number}: text after [End]')
        if not text.startswith('['):
            if state == 'header':
                raise ValueError(f'{number}: unexpected header data')
            (network if state == 'network' else noise).append((number, text))
            continue
        keyword, close, value = text.partition(']')
        key = keyword[1:]
        value = value.strip()
        if not close:
            raise ValueError(f'{number}: malformed keyword')
        if key in ('NETWORK DATA', 'NOISE DATA', 'END'):
            if value:
                raise ValueError(f'{number}: unexpected keyword arguments')
            if key == 'NETWORK DATA' and state == 'header':
                state = 'network'
            elif key == 'NOISE DATA' and state == 'network' and 'NUMBER OF NOISE FREQUENCIES' in header:
                state = 'noise'
            elif key == 'END' and state in ('network', 'noise'):
                state = 'end'
            else:
                raise ValueError(f'{number}: misplaced [{key}]')
            continue
        if state != 'header' or key in header:
            raise ValueError(f'{number}: duplicate or misplaced [{key}]')
        if key in ('NUMBER OF FREQUENCIES', 'NUMBER OF NOISE FREQUENCIES'):
            if not value.isascii() or not value.isdecimal() or int(value) <= 0:
                raise ValueError(f'{number}: expected a positive count')
            header[key] = int(value)
        elif key == 'TWO-PORT DATA ORDER' and value in ('21_12', '12_21'):
            header[key] = value
        elif key == 'MATRIX FORMAT' and value == 'FULL':
            header[key] = value
        elif key == 'REFERENCE' and [float(v) for v in value.split()] == [50., 50.]:
            header[key] = value
        else:
            raise ValueError(f'{number}: unsupported [{key}] {value}')
    if state != 'end' or not {'NUMBER OF FREQUENCIES', 'TWO-PORT DATA ORDER'} <= header.keys():
        raise ValueError('Missing required Touchstone 2 keyword')
    if len(noise) != header.get('NUMBER OF NOISE FREQUENCIES', 0):
        raise ValueError('[Number of Noise Frequencies] mismatch')
    return version, options, header, network, noise


def numbers(number, text):
    try:
        values = [float(word.replace('D', 'E')) for word in text.split()]
    except ValueError as exc:
        raise ValueError(f'{number}: invalid numeric record') from exc
    if not all(math.isfinite(v) for v in values):
        raise ValueError(f'{number}: non-finite input')
    return values


def complex_pair(x, y, mode):
    if mode == 'RI':
        return complex(x, y)
    magnitude = x if mode == 'MA' else 10 ** (x / 20)
    if magnitude < 0:
        raise ValueError('Negative network magnitude')
    return cmath.rect(magnitude, math.radians(y))


def parse_s2p(raw):
    lines = []
    for number, line in enumerate(raw.decode('utf-8-sig', errors='replace').splitlines(), 1):
        text = line.partition('!')[0].strip().upper()
        if text:
            lines.append((number, text))
    if not lines:
        raise ValueError('Empty Touchstone file')
    if lines[0][1].startswith('['):
        version, (scale, mode), header, network, noise = v2_sections(lines)
    else:
        version = '1.x'
        scale, mode = option_line(lines[0], legacy=True)
        header, network, noise = {}, lines[1:], []

    points, parts = [], []
    for index, (number, text) in enumerate(network):
        values = numbers(number, text)
        # Version 1 has an implicit boundary. Check only between complete S matrices.
        if (version == '1.x' and not parts and points and len(values) == 5
                and values[0] * scale <= points[-1][0]):
            noise = network[index:]
            break
        if (not parts and len(values) not in (3, 5, 7, 9)) or (parts and len(values) not in (2, 4, 6)):
            raise ValueError(f'{number}: incomplete pairs or inconsistent continuation')
        parts.extend(values)
        if len(parts) < 9:
            continue
        if len(parts) > 9:
            raise ValueError(f'{number}: too many network columns')
        f = parts[0] * scale
        if f < 0 or (points and f <= points[-1][0]):
            raise ValueError(f'{number}: network frequency must increase')
        s = [complex_pair(parts[k], parts[k+1], mode) for k in range(1, 9, 2)]
        if header.get('TWO-PORT DATA ORDER') == '12_21':
            s[1], s[2] = s[2], s[1]
        points.append((f, s))
        parts = []
    if not points or parts:
        raise ValueError('Empty network or incomplete matrix')
    if len(points) != header.get('NUMBER OF FREQUENCIES', len(points)):
        raise ValueError('[Number of Frequencies] mismatch')

    previous = None
    for number, text in noise:
        values = numbers(number, text)
        if len(values) != 5 or values[2] < 0 or values[4] < 0:
            raise ValueError(f'{number}: invalid five-column noise record')
        f = values[0] * scale
        if f < 0 or (previous is not None and f <= previous):
            raise ValueError(f'{number}: invalid noise frequency sequence')
        previous = f
    return points, {'touchstone_version':version, 'noise_block_skipped':bool(noise),
                    'noise_rows_skipped':len(noise)}


def read_s2p(path):
    """兼容原先只返回网络频点的读取接口。"""
    return parse_s2p(Path(path).read_bytes())[0]
