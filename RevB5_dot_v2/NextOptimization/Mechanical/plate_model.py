"""四点支承矩形板的 Ritz 线弹性估算。尺寸 mm，力 N，弹性模量 MPa。"""
import numpy as np
from numpy.polynomial.legendre import Legendre, leggauss

from design import BOSS, HOLES, J12


def basis_derivatives(order, length, points, derivative=0):
    coordinate = 2 * np.asarray(points) / length - 1
    scale = (2 / length) ** derivative
    return np.stack([scale * Legendre.basis(i).deriv(derivative)(coordinate)
                     for i in range(order + 1)], axis=-1)


def gram(order, length):
    nodes, weights = leggauss(order + 1)
    positions = (nodes + 1) * length / 2
    weights = weights * length / 2
    b = [basis_derivatives(order, length, positions, degree) for degree in range(3)]
    return {(i, j): b[i].T @ (weights[:, None] * b[j])
            for i in range(3) for j in range(3)}


def footprint_integral(order, length, center, side):
    nodes, weights = leggauss(order + 1)
    return (weights * side / 2) @ basis_derivatives(order, length, center + side * nodes / 2)


def deflection(pressure_kpa, modulus_mpa=16000., poisson=.18, order=10,
               board_mm=(42., 40.), thickness_mm=1.6):
    """均布 TIM 压力、仅孔心限位、自由边缘；连接器刚度/限位柱柔度未建模。"""
    if not (pressure_kpa >= 0 and modulus_mpa > 0 and 0 <= poisson < .5
            and thickness_mm > 0 and order >= 3):
        raise ValueError('输入参数超出薄板模型范围')
    a, b = board_mm
    gx, gy = gram(order, a), gram(order, b)
    curvature = (np.kron(gx[2, 2], gy[0, 0]) + np.kron(gx[0, 0], gy[2, 2])
                 + poisson * (np.kron(gx[2, 0], gy[0, 2]) + np.kron(gx[0, 2], gy[2, 0]))
                 + 2 * (1 - poisson) * np.kron(gx[1, 1], gy[1, 1]))
    rigidity = modulus_mpa * thickness_mm**3 / (12 * (1 - poisson**2))
    def shape(x, y):
        return np.kron(basis_derivatives(order, a, x), basis_derivatives(order, b, y))
    supports = np.array([shape(x, y) for x, y in HOLES])
    stiffness = np.block([[rigidity * curvature, supports.T],
                          [supports, np.zeros((4, 4))]])
    x, y, side = BOSS
    load = pressure_kpa / 1000 * np.kron(footprint_integral(order, a, x, side),
                                         footprint_integral(order, b, y, side))
    solution = np.linalg.solve(stiffness, np.r_[load, np.zeros(4)])
    coeff, reactions = solution[:-4], solution[-4:]
    assert np.max(np.abs(supports @ coeff)) < 1e-8
    force_n = pressure_kpa * side**2 / 1000
    assert abs(sum(reactions) - force_n) < 1e-8
    # 两个固定孔、两孔中点与对应板边的 RF 中心。各端独立求最大高差。
    interfaces = []
    for pair, edge in ((J12[:2], 0.), (J12[2:], a)):
        center_y = (pair[0][1] + pair[1][1]) / 2
        points = [*pair, (pair[0][0], center_y), (edge, center_y)]
        interfaces.append(float(np.ptp([shape(*p) @ coeff for p in points])))
    # 规则采样包含垫片四角与中心；最大值只代表该样本网格。
    sample = np.linspace(-side / 2, side / 2, 9)
    wx = basis_derivatives(order, a, x + sample)
    wy = basis_derivatives(order, b, y + sample)
    patch = wx @ coeff.reshape(order + 1, order + 1) @ wy.T
    return dict(载荷_N=force_n, U1中心挠度_mm=float(shape(x, y) @ coeff),
                U1垫区采样最大挠度_mm=float(np.max(np.abs(patch))),
                J1采样点高差_mm=interfaces[0], J2采样点高差_mm=interfaces[1])
