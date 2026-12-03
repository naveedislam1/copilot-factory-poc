"""Smooth line paths for the SVG charts (Catmull-Rom spline turned into cubic Bezier segments)."""


def smooth_path(points: list[tuple[float, float]]) -> str:
    """An SVG path through every point with no corners. One point gives an empty path."""
    if len(points) < 2:
        return ""
    d = [f"M{points[0][0]:.1f},{points[0][1]:.1f}"]
    for i in range(len(points) - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1, p2 = points[i], points[i + 1]
        p3 = points[i + 2] if i + 2 < len(points) else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        c1y = min(max(c1[1], 0), 210)  # never dip below 0% or above 100%
        c2y = min(max(c2[1], 0), 210)
        d.append(f"C{c1[0]:.1f},{c1y:.1f} {c2[0]:.1f},{c2y:.1f} {p2[0]:.1f},{p2[1]:.1f}")
    return " ".join(d)
