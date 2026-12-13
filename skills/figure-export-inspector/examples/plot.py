def make_figure():
    try:
        import contextlib as _ctx, sys as _sys
        with _ctx.redirect_stdout(_sys.stderr):
            from matplotlib import pyplot as plt
    except ImportError as exc:
        raise RuntimeError('Missing rendering dependency: '+str(exc.name)) from exc
    fig, ax=plt.subplots()
    ax.plot([1,2,3],[2,4,3],marker="o",color="#116479")
    ax.set(xlabel="Time (s)",ylabel="Signal (a.u.)")
    return fig
