"""Constants and material curve data specified in IS 456:2000.

This is the only place where these values are defined. Other modules import them from here. This module must
not import anything else from ``rcdesign``, so that every other module can use it.
"""

from fractions import Fraction

import numpy as np
import numpy.typing as ntp


#: Partial safety factor for concrete, 1.5
gamma_c: Fraction = Fraction(3, 2)
#: Partial safety factor for reinforcement, 1.15
gamma_s: Fraction = Fraction(115, 100)
#: Strain at which the stress in concrete reaches its design value
ecy: float = 0.002
#: Ultimate strain in concrete in flexure
ecu: float = 0.0035
#: Ratio of the strength of concrete in the structure to its characteristic strength
fck_factor: float = 0.67
#: Modulus of elasticity of reinforcement, in N/mm^2
Es: float = 2e5
#: Inelastic part of the least strain required in tension reinforcement at failure, ``fd / Es + es_inel``. It is a
#: property of the steel, and equals ``ecy`` only by coincidence
es_inel: float = 0.002

# fdc, and k1 which depends on it, use 2/3 on purpose. They are 0.5% lower than values based on fck_factor (0.67), which
# Concrete.fd and LSMBeam use. Nothing else in the package uses fdc or k1
fdc: Fraction = Fraction(2, 3) / gamma_c
fds: Fraction = 1 / gamma_s
_A1: Fraction = Fraction(2, 3) * Fraction(4, 7)
_A2: Fraction = Fraction(3, 7)
_A = _A1 + _A2
k1: Fraction = _A * fdc
k2: Fraction = 1 - (_A1 * (Fraction(5, 8) * Fraction(4, 7)) + _A2 * (Fraction(4, 7) + Fraction(1, 2) * Fraction(3, 7))) / _A

#: Points on the stress-strain curve of HYSD bars. Each row has the stress, as a fraction of the design strength, and
#: the inelastic strain at that stress
inel_strain: ntp.NDArray = np.array(
    [[0.8, 0.0], [0.85, 0.0001], [0.9, 0.0003], [0.95, 0.0007], [0.975, 0.001], [1, 0.002]]
)
