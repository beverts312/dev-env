source $DEV_ENV_HOME/aliases/aws.sh
source $DEV_ENV_HOME/aliases/azure.sh
source $DEV_ENV_HOME/aliases/be.sh
source $DEV_ENV_HOME/aliases/docker.sh
source $DEV_ENV_HOME/aliases/gcp.sh
source $DEV_ENV_HOME/aliases/git.sh
source $DEV_ENV_HOME/aliases/java.sh
source $DEV_ENV_HOME/aliases/jsts.sh
source $DEV_ENV_HOME/aliases/kube.sh
source $DEV_ENV_HOME/aliases/python.sh
source $DEV_ENV_HOME/aliases/terraform.sh


# navigation
alias cd..='cd ../'                                                             # Go back 1 directory level (for fast typers)
alias ..='cd ../'                                                               # Go back 1 directory level
alias ...='cd ../../'                                                           # Go back 2 directory levels
alias .3='cd ../../../'                                                         # Go back 3 directory levels
alias .4='cd ../../../../'                                                      # Go back 4 directory levels
alias .5='cd ../../../../../'                                                   # Go back 5 directory levels
alias .6='cd ../../../../../../'                                                # Go back 6 directory levels
alias ~='cd ~'                                                                  # Go Home

# other
alias ls='ls -G'                                                                # Colorize ls
alias ll='ls -lah'                                                              # Long ls with human readable sizes
alias ports='netstat -tulanp'                                                   # Show Ports
alias a='alias'                                                                 # Alias
alias c='clear'                                                                 # Clear terminal display
alias nyan='docker run -it --rm supertest2014/nyan'                             # Show nyancat
alias devserv='python -m http.server -b 127.0.0.1 8000'
alias newpass='openssl rand -base64 15'
alias toBase64="be convert base64"
alias jsonToCsv="be convert json-csv"
txt() {
  dig -t txt ${1}
}
psaux() {
  ps aux | grep $1 | grep -v grep | awk '{$1=$3=$4=$5=$6=$7=$8=$9=$10=""; print $0}'
}
sshc() {
  cat ~/.ssh/config | grep -w Host | awk '{print $2}'
}
h() {
  history | grep $1
}

# network

checkPidTraffic() {
  sudo strace -p $1 -e trace=network -s 10000
}

# macos
alias flushdns='be dns flush-local'

alias ag='agy-ide'

# dev container (docker-compose.yml in this repo; works from any directory)
# devc starts Claude with the current directory as the workspace. Args are `docker compose run`
# flags, e.g. `devc --service-ports` to publish be's ports, `devc --entrypoint zsh` for a shell
devc() {
  WORKSPACE_DIR="$PWD" WORKSPACE_NAME="${PWD##*/}" \
    docker compose -f "$DEV_ENV_HOME/docker-compose.yml" run --rm "$@" dev
}
alias devcb='docker compose -f "$DEV_ENV_HOME/docker-compose.yml" build'                         # Build the dev container image
ezgource() {
  name=$(printf '%s\n' "${PWD##*/}")-$(date +%s).mp4
  res=1920x1080
  day_seconds=${1:-5}
  gource -s ${day_seconds} -${res} -o - | ffmpeg -y -r 60 -f image2pipe -vcodec ppm -i - -vcodec libx264 -preset ultrafast -pix_fmt yuv420p -crf 1 -threads 0 -bf 0 ${name}
}


run_ci() {
  branch_name=$(git symbolic-ref -q HEAD)
  branch_name=${branch_name##refs/heads/}
  branch_name=${branch_name:-HEAD}
  # sha=$(git rev-parse HEAD)
  gh workflow run ci.yml --ref ${branch_name}
  # workflow_id=$(gh run ls --workflow=ci.yml -c ${sha} -L 1 | awk '{print $7}')
  # gh run watch ${workflow_id}
}
