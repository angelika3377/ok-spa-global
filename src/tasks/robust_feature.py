"""Raw-first robust fallback for ok-script feature templates."""

from __future__ import annotations

import cv2

from ok.feature.Box import Box

from src.template_vision import find_template_matches


class RobustFeatureMixin:
    """Retry failed ordinary feature lookups with lighting/scale tolerance.

    The original ok-script lookup runs first and its boxes are returned
    untouched whenever it found anything.  Only an empty, unmodified lookup
    enters the robust pass.  Lookups with custom preprocessors, masks,
    inline templates or match methods keep their original behaviour.
    """

    # feature name -> (x, y, to_x, to_y), relative to the frame.  Limits only
    # the slow robust retry; the ordinary lookup keeps its own search area.
    ROBUST_REGIONS = {}

    def find_feature(
        self,
        feature_name=None,
        horizontal_variance=0,
        vertical_variance=0,
        threshold=0,
        use_gray_scale=False,
        x=-1,
        y=-1,
        to_x=-1,
        to_y=-1,
        width=-1,
        height=-1,
        box=None,
        canny_lower=0,
        canny_higher=0,
        frame_processor=None,
        template=None,
        match_method=cv2.TM_CCOEFF_NORMED,
        screenshot=False,
        mask_function=None,
        frame=None,
        limit=0,
        target_height=0,
    ):
        boxes = super().find_feature(
            feature_name=feature_name,
            horizontal_variance=horizontal_variance,
            vertical_variance=vertical_variance,
            threshold=threshold,
            use_gray_scale=use_gray_scale,
            x=x,
            y=y,
            to_x=to_x,
            to_y=to_y,
            width=width,
            height=height,
            box=box,
            canny_lower=canny_lower,
            canny_higher=canny_higher,
            frame_processor=frame_processor,
            template=template,
            match_method=match_method,
            screenshot=screenshot,
            mask_function=mask_function,
            frame=frame,
            limit=limit,
            target_height=target_height,
        )
        if boxes or not isinstance(feature_name, str):
            return boxes
        if (
            template is not None
            or use_gray_scale
            or canny_lower != 0
            or canny_higher != 0
            or frame_processor is not None
            or mask_function is not None
            or target_height > 0
            or match_method != cv2.TM_CCOEFF_NORMED
        ):
            return boxes
        image = frame if frame is not None else self.executor.frame
        if image is None or getattr(image, "ndim", 0) < 3:
            return boxes
        feature_set = self.executor.feature_set
        try:
            feature_set.ensure_feature(feature_name)
            feature = feature_set.feature_dict.get(feature_name)
        except Exception:
            return boxes
        if feature is None or getattr(feature, "mask", None) is not None:
            return boxes
        if box is not None and isinstance(box, str):
            box = self.get_box_by_name(box)
        resolved_threshold = float(threshold or feature_set.default_threshold or 0.8)
        horizontal = float(horizontal_variance or feature_set.default_horizontal_variance)
        vertical = float(vertical_variance or feature_set.default_vertical_variance)

        if box is not None:
            search_x1 = max(box.x, 0)
            search_y1 = max(box.y, 0)
            search_x2 = min(box.x + box.width, image.shape[1])
            search_y2 = min(box.y + box.height, image.shape[0])
        elif x != -1 and y != -1:
            frame_height, frame_width, *_ = image.shape
            if width == -1:
                width = to_x - x
            if height == -1:
                height = to_y - y
            search_x1 = round(x * frame_width)
            search_y1 = round(y * frame_height)
            search_x2 = round((x + width) * frame_width)
            search_y2 = round((y + height) * frame_height)
        else:
            x_offset = feature_set.width * horizontal
            y_offset = feature_set.height * vertical
            if feature.scaling != 1:
                if horizontal == 0:
                    x_offset = 1
                if vertical == 0:
                    y_offset = 1
            search_x1 = max(0, round(feature.x - x_offset))
            search_y1 = max(0, round(feature.y - y_offset))
            search_x2 = min(feature_set.width, round(feature.x + feature.width + x_offset))
            search_y2 = min(feature_set.height, round(feature.y + feature.height + y_offset))
        region = self.ROBUST_REGIONS.get(feature_name)
        if region is not None:
            frame_height, frame_width = image.shape[:2]
            search_x1 = max(search_x1, round(region[0] * frame_width))
            search_y1 = max(search_y1, round(region[1] * frame_height))
            search_x2 = min(search_x2, round(region[2] * frame_width))
            search_y2 = min(search_y2, round(region[3] * frame_height))
        search_x1 = max(0, min(int(search_x1), image.shape[1]))
        search_y1 = max(0, min(int(search_y1), image.shape[0]))
        search_x2 = max(search_x1, min(int(search_x2), image.shape[1]))
        search_y2 = max(search_y1, min(int(search_y2), image.shape[0]))
        search_area = image[search_y1:search_y2, search_x1:search_x2, :3]
        if search_area.size == 0:
            return boxes
        try:
            matches = find_template_matches(
                search_area, feature.mat, threshold=resolved_threshold,
            )
        except (cv2.error, ValueError, TypeError):
            return boxes
        if limit > 0:
            matches = matches[:limit]
        return [
            Box(
                int(match.x + search_x1),
                int(match.y + search_y1),
                max(1, int(match.width)),
                max(1, int(match.height)),
                float(match.score),
                feature_name,
            )
            for match in matches
        ]
