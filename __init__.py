from .nodes import IhorResize

WEB_DIRECTORY = "./js"

NODE_CLASS_MAPPINGS = {
    "IhorResize": IhorResize,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "IhorResize": "Ihor Resize",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
