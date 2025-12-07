from fastapi import Request, HTTPException

def require_role(min_role: str):
    """
    Roles: consumer < tester < admin
    """
    hierarchy = {"consumer": 1, "tester": 2, "admin": 3}

    def checker(request: Request):
        role = getattr(request.state, "api_role", None)
        if role is None:
            raise HTTPException(status_code=401, detail="Not authorized.")

        if hierarchy.get(role, 0) < hierarchy.get(min_role, 0):
            raise HTTPException(status_code=403, detail="Not enough permissions for this endpoint.")

    return checker
