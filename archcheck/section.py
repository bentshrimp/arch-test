"""삼각형 메시를 수평면으로 자른 단면. 간섭 검사와 평면도가 같은 함수를 쓴다."""
import numpy as np
import shapely
from scipy.sparse import coo_array
from scipy.sparse.csgraph import connected_components


def section(verts, faces, z):
    heights = verts[:, 2] - z
    # 꼭짓점이 정확히 절단면에 있으면 선분이 겹치므로 아주 조금 비켜 자른다.
    if np.any(np.abs(heights) < 1e-7):
        heights = heights + 2e-7
    above = heights[faces] > 0
    crossing = above.any(1) & ~above.all(1)
    if not crossing.any():
        return shapely.Polygon()
    count, labels = connected_components(
        coo_array((np.ones(len(faces) * 2), (faces[:, [0, 1]].ravel(), faces[:, [1, 2]].ravel())),
                  shape=(len(verts), len(verts))), directed=False)
    parts = {}
    for face in faces[crossing]:
        points = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            # 이웃한 삼각형이 같은 점을 얻도록 모서리 방향을 통일한다.
            i, j = sorted((face[a], face[b]))
            if (heights[i] > 0) != (heights[j] > 0):
                t = heights[i] / (heights[i] - heights[j])
                points.append(tuple(np.round(verts[i, :2] + t * (verts[j, :2] - verts[i, :2]), 6)))
        if points[0] != points[1]:
            parts.setdefault(labels[face[0]], []).append(points)
    return shapely.union_all([shapely.build_area(shapely.union_all([shapely.LineString(s) for s in lines]))
                              for lines in parts.values()])
