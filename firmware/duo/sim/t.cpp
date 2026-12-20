#include <cstdint>
#include <cstdio>
#include <cassert>
#include <cstring>
#define LCD_W 128
#define LCD_H 64
#define FH 8
#define SOLID 0
template<class T>T limit(T a,T b,T c){return b<a?a:b>c?c:b;}
uint8_t buf[1024];int warning=0;
void lcdClear(){memset(buf,0,1024);}
void lcdRefreshWait(){} void lcdRefresh(){}
void lcdDraw1bitBitmap(int x,int y,const uint8_t*p,int i){assert(!x&&!i&&y<=56&&p[0]==128&&p[1]==8);memcpy(buf+y*16,p+2,128);}
void lcdDrawFilledRect(int,int,int,int,int,int){}
int getTextWidth(const char*){return 1;}
void lcdDrawText(int,int,const char*){warning++;}
#include "startup_shutdown.cpp"
int main(){for(int i=0;i<24;i++){if(i<12)drawStartupAnimation(i*100,1500);else drawShutdownAnimation((i-12)*100,1500,nullptr);fwrite(buf,1,1024,stdout);}drawShutdownAnimation(100,1500,"warning");assert(warning==1);drawSleepBitmap();fwrite(buf,1,1024,stdout);}
