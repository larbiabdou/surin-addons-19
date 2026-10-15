def dz_stamp_amount(amount):
    """Droit de timbre sur les paiements en espèces, d'après le montant TTC."""
    if amount <= 300:
        return 0.0
    if amount <= 30000:
        return amount * 0.01
    if amount <= 100000:
        return amount * 0.015
    return amount * 0.02


def stamp_product(env):
    return env.ref('surin_l10n_dz.product_product_service_stamp', raise_if_not_found=False)
