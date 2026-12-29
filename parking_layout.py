"""Find an unoccupied rectangle on one virtual display, never resize."""
def overlaps(a,b):
    return min(a[2],b[2])>max(a[0],b[0]) and min(a[3],b[3])>max(a[1],b[1])

def contained(a,b):
    return b[0]<=a[0]<a[2]<=b[2] and b[1]<=a[1]<a[3]<=b[3]

def valid_layout(rects,work):
    return all(contained(r,work) for r in rects) and not any(
        overlaps(a,b) for i,a in enumerate(rects) for b in rects[i+1:])

def size(rect):
    return rect[2]-rect[0],rect[3]-rect[1]

def park_layout(work, existing, requested):
    """Keep earlier windows in place; fail atomically if no full-size slot fits."""
    l,t,r,b=work
    w,h=requested
    if min(w,h)<=0 or not valid_layout(existing,work):
        raise ValueError("Invalid parking geometry")
    xs={l,r-w};ys={t,b-h}
    for a in existing:
        xs.update((a[2],a[0]-w));ys.update((a[3],a[1]-h))
    # Bottom-left packing: deterministic rows, no resizing or reflow of old windows.
    for y in sorted(ys):
        for x in sorted(xs):
            q=x,y,x+w,y+h
            if contained(q,work) and not any(overlaps(q,a) for a in existing):
                return list(existing)+[q]
    raise ValueError("No full-size space on virtual display")
