/* Scalar CSG evaluator. No geometry changes, allocation per batch, or external runtime. */
#include <stdlib.h>
#include <math.h>
#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif
EXPORT int csg_evaluate(const double *points, int count, const int *nodes, int node_count,
    const double *coeff, const int *kinds, const double *nonlinear, int root,
    double *output, int *output_ids) {
    double *v=(double*)malloc(sizeof(double)*(size_t)node_count);
    int *ids=output_ids ? (int*)malloc(sizeof(int)*(size_t)node_count) : NULL;
    if (!v || (output_ids && !ids)) {free(v);free(ids);return -1;}
    for (int p=0;p<count;p++) {
        double x=points[p*3],y=points[p*3+1],z=points[p*3+2];
        double f[10]={x*x,y*y,z*z,x*y,y*z,x*z,x,y,z,1.};
        for (int n=0;n<node_count;n++) {
            int op=nodes[n*3],a=nodes[n*3+1],b=nodes[n*3+2];
            if(op==0) {
                if (kinds[a]) {
                    const double *t=nonlinear+a*16;
                    double q[3]={x*t[0]+y*t[3]+z*t[6]+t[9],x*t[1]+y*t[4]+z*t[7]+t[10],x*t[2]+y*t[5]+z*t[8]+t[11]};
                    int axis=kinds[a]-1, first=(axis+1)%3,second=(axis+2)%3;
                    double rho=hypot(q[first],q[second]),ax=q[axis]/t[13],rad=(rho-t[12])/t[14];
                    v[n]=(ax*ax+rad*rad-1.)*t[15];
                } else {
                    const double *c=coeff+a*10;double sum=0.;
                    for(int j=0;j<10;j++)sum+=c[j]*f[j];
                    v[n]=sum;
                }
                if(ids)ids[n]=a+1;
            } else if(op==1) {v[n]=-v[a];if(ids)ids[n]=-ids[a];}
            else {
                int take=(op==2) ? (v[a]<=v[b]) : (v[a]>=v[b]);
                v[n]=take?v[a]:v[b];if(ids)ids[n]=take?ids[a]:ids[b];
            }
        }
        output[p]=v[root];if(ids)output_ids[p]=ids[root];
    }
    free(v);free(ids);return 0;
}
