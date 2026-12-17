"""Open-frame whitebox approximations for crane components."""
import math

GANTRY = 'SM_Tiger_Shipyard_GantrycraneBig_'
NAMES = {
    GANTRY + '01_Side': 'side', GANTRY + '01_Top': 'girder',
    GANTRY + '01_Wheels': 'base', GANTRY + 'Trolley_011': 'trolley',
    'SM_Tiger_Dock_Crane_01_Base1': 'tower',
    'SM_Tiger_Dock_Crane_01_Top1': 'dock_arm',
    'SM_Crane_Arm': 'arm', 'SM_Crane_Base': 'base',
    'SM_Crane_Lift': 'lift', 'SM_Crane_Tower': 'tower',
}


def _gantry(mesh, bounds, style):
    x0, z0, y0, x1, z1, y1 = bounds
    xm, zm = (x0+x1)/2, (z0+z1)/2
    height = y1-y0
    if style == 'girder':
        mesh.box((x0, y0, z0), (x1, y1, z1))
    elif style == 'side':
        # The wheels are centered near the ends of the side's local z span.
        for z in (z0*.92+zm*.08, z1*.92+zm*.08):
            mesh.beam((xm, y0, z), (xm, y1, zm), 1.1)
        mesh.beam((xm, y0+height*.32, z0*.65+zm*.35),
                  (xm, y0+height*.32, z1*.65+zm*.35), .45)
    else:
        lower = y0 + height*.08
        upper = y0 + height*.75
        mesh.box((x0*.55+xm*.45, y0, z0*.45+zm*.55),
                 (x1*.55+xm*.45, lower, z1*.45+zm*.55))
        mesh.box((x0*.7+xm*.3, upper, z0*.45+zm*.55),
                 (x1*.7+xm*.3, y1, z1*.45+zm*.55))
        for x in (x0*.4+xm*.6, x1*.4+xm*.6):
            mesh.beam((x, lower, zm), (x, upper, zm), .12)


def _arm(mesh, bounds, dock):
    x0, z0, y0, x1, z1, y1 = bounds
    xm, zm = (x0+x1)/2, (z0+z1)/2
    if dock:
        # The tapered dock jib points toward negative local x.
        root = (0, y0+1, zm)
        tip = (x0, y1, zm)
        for z in (z0*.45+zm*.55, z1*.45+zm*.55):
            mesh.beam((0, y0+1, z), tip, .45)
        mesh.beam(root, (x0, y1-2, zm), .35)
        for i in range(1, 6):
            t = i/6
            mesh.beam((x0*t, y0+1+(y1-y0-3)*t, zm),
                      (x0*t, y0+1+(y1-y0-1)*t, zm), .2)
    else:
        # The long tower-crane jib runs along local z; its mast is near z=-9.
        base = y0 + (y1-y0)*.12
        top = y0 + (y1-y0)*.34
        for x in (x0*.4+xm*.6, x1*.4+xm*.6):
            mesh.beam((x, base, z0), (x, base, z1), .3)
            mesh.beam((x, base, z0), (xm, top, z0), .25)
            for i in range(8):
                za = z0+(z1-z0)*i/8
                zb = z0+(z1-z0)*(i+1)/8
                mesh.beam((x, base, za), (xm, top, zb), .18)
        mesh.beam((xm, top, z0), (xm, top, z1), .3)
        mast_z = min(max(-9., z0), z1)
        mesh.beam((xm, y1, mast_z), (xm, top, z0), .2)
        mesh.beam((xm, y1, mast_z), (xm, top, z1), .2)


def _frame(mesh, bounds, style):
    x0, z0, y0, x1, z1, y1 = bounds
    width = max(min(x1-x0, z1-z0, y1-y0)*.1, .04)
    for x in (x0, x1):
        for z in (z0, z1):
            mesh.beam((x, y0, z), (x, y1, z), width)
        mesh.beam((x, y0, z0), (x, y1, z1), width)
        mesh.beam((x, y1, z0), (x, y0, z1), width)
    for y in (y0, y1):
        for z in (z0, z1):
            mesh.beam((x0, y, z), (x1, y, z), width)
        for x in (x0, x1):
            mesh.beam((x, y, z0), (x, y, z1), width)


def crane(part, mesh):
    name = part['name']
    style = NAMES.get(name)
    if style is None:
        return False
    x0, z0, y0, x1, z1, y1 = part['local_bounds_m']
    if name.startswith(GANTRY):
        a, b, c, d = part['transform'][:4]
        scale = (math.hypot(a, b) + math.hypot(c, d)) / 2
        y0, y1 = y0 * scale, y1 * scale
    if x1 <= x0 or z1 <= z0 or y1 <= y0:
        return True
    bounds = (x0, z0, y0, x1, z1, y1)
    if style in ('side', 'girder', 'trolley'):
        _gantry(mesh, bounds, style)
    elif style in ('arm', 'dock_arm'):
        _arm(mesh, bounds, style == 'dock_arm')
    else:
        _frame(mesh, bounds, style)
    return True
