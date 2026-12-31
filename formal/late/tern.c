/* Three-valued simulation of an and-inverter graph, 64 cases at a time.
 *
 * Every node has two words: h (bit k set: in case k the node may be 1) and l (it may be 0).
 * A known 1 is h=1 l=0, a known 0 is h=0 l=1, unknown is both.  An AND with a known 0 is a known 0
 * whatever the other side is; an inverter swaps the two words.  So what comes out known is what the
 * circuit does for every way of filling in the unknowns.
 *
 * fvar lists nodes somebody has decided (in ascending order): in the cases of fmask the node takes fval
 * instead of what its inputs say.  The caller tries both values, in different cases.
 * SPDX-License-Identifier: Apache-2.0
 */
typedef unsigned long long u64;

void tern_eval(int nand, const unsigned *lhs, const unsigned *r0, const unsigned *r1, u64 *h, u64 *l,
               int nf, const unsigned *fvar, const u64 *fmask, const u64 *fval)
{
    int f = 0;
    for (int k = 0; k < nand; k++) {
        unsigned a = r0[k], b = r1[k], v = lhs[k];
        u64 ha = (a & 1) ? l[a >> 1] : h[a >> 1], la = (a & 1) ? h[a >> 1] : l[a >> 1];
        u64 hb = (b & 1) ? l[b >> 1] : h[b >> 1], lb = (b & 1) ? h[b >> 1] : l[b >> 1];
        u64 hv = ha & hb, lv = la | lb;
        if (f < nf && fvar[f] == v) {
            hv = (hv & ~fmask[f]) | (fval[f] & fmask[f]);
            lv = (lv & ~fmask[f]) | (~fval[f] & fmask[f]);
            f++;
        }
        h[v] = hv; l[v] = lv;
    }
}
