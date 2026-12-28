"""Plane geometry in plain floats. Private to mento.

Everything here takes and returns floats in one consistent length unit that
the caller picks, and imports only the standard library: no pint, no numpy, no
shapely. It knows no design code and no effective depth. The public objects
that carry units are built on top of it, and each design code composes its own
quantities from what it returns.

- :mod:`mento._geometry.lines`: integrals along a polyline.
- :mod:`mento._geometry.regions`: integrals over a region.
- :mod:`mento._geometry.edges`: free edges of the slab, as lines.
- :mod:`mento._geometry.contours`: the contour at a distance around a rectangle,
  closed or running to free edges.
"""
